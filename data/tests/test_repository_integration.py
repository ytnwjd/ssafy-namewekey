"""storage/repository.py 실제 PostgreSQL 통합 테스트.

    테스트 DB를 띄우고 아래처럼 실행한다.

    RUN_DB_TESTS=1 POSTGRES_DB=... POSTGRES_USER=... POSTGRES_PASSWORD=... \
        python -m pytest tests/test_repository_integration.py -v

각 테스트는 실행마다 고유한 수집원·기업·URL을 만들고, 끝나면 자신이 만든 행만 지운다.
기존 데이터나 스키마는 건드리지 않는다.
"""

import os
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from uuid import uuid4
from zoneinfo import ZoneInfo

import pytest

from common.models import Article, CollectStats
from storage.db import get_connection
from storage.repository import save

pytestmark = pytest.mark.skipif(
    os.getenv("RUN_DB_TESTS") != "1",
    reason="RUN_DB_TESTS=1 과 테스트 DB 접속 정보가 있을 때만 실행",
)

KST = ZoneInfo("Asia/Seoul")


@pytest.fixture
def env():
    """테스트 전용 수집원 2개·기업 2개를 등록하고, 끝나면 이 테스트가 만든 행만 삭제한다."""
    run_id = uuid4().hex[:12]
    data = {
        "source": f"test_src_{run_id}",
        "other_source": f"test_src2_{run_id}",
        "company_a": f"테스트기업A_{run_id}",
        "company_b": f"테스트기업B_{run_id}",
        "url_prefix": f"https://integration-test.invalid/{run_id}/",
    }
    with get_connection() as conn, conn.cursor() as cur:
        cur.execute(
            "INSERT INTO news_source (name, type) VALUES (%s, 'api'), (%s, 'rss')",
            (data["source"], data["other_source"]),
        )
        cur.execute(
            "INSERT INTO company (name) VALUES (%s), (%s)",
            (data["company_a"], data["company_b"]),
        )

    yield data

    with get_connection() as conn, conn.cursor() as cur:
        cur.execute("DELETE FROM news_article WHERE url LIKE %s", (data["url_prefix"] + "%",))
        cur.execute(
            "DELETE FROM collect_log WHERE source IN (%s, %s)",
            (data["source"], data["other_source"]),
        )
        cur.execute(
            "DELETE FROM company WHERE name IN (%s, %s)", (data["company_a"], data["company_b"])
        )
        cur.execute(
            "DELETE FROM news_source WHERE name IN (%s, %s)",
            (data["source"], data["other_source"]),
        )


def make_article(env, path: str, **overrides) -> Article:
    now = datetime.now(timezone.utc)
    fields = dict(
        url=env["url_prefix"] + path,
        source=env["source"],
        title=f"기사 {path}",
        summary=None,
        publisher=None,
        published_at=now,
        collected_at=now,
        companies=[env["company_a"]],
    )
    fields.update(overrides)
    return Article(**fields)


def make_stats(source: str, **overrides) -> CollectStats:
    now = datetime.now(timezone.utc)
    fields = dict(source=source, started_at=now, finished_at=now, fetched=1, valid=1, skipped=0)
    fields.update(overrides)
    return CollectStats(**fields)


def counts(result) -> tuple[int, int, int, int]:
    return (result.inserted, result.updated, result.unchanged, result.failed)


def fetch_one(sql: str, params: tuple):
    with get_connection() as conn, conn.cursor() as cur:
        cur.execute(sql, params)
        return cur.fetchone()


def fetch_all(sql: str, params: tuple):
    with get_connection() as conn, conn.cursor() as cur:
        cur.execute(sql, params)
        return cur.fetchall()


def article_row(url: str):
    """(title, summary, publisher, source_name, published_at, collected_at, updated_at)"""
    return fetch_one(
        """
        SELECT a.title, a.summary, a.publisher, s.name,
               a.published_at, a.collected_at, a.updated_at
        FROM news_article a JOIN news_source s ON s.id = a.source_id
        WHERE a.url = %s
        """,
        (url,),
    )


def linked_companies(url: str) -> set[str]:
    rows = fetch_all(
        """
        SELECT c.name FROM article_company ac
        JOIN news_article a ON a.id = ac.article_id
        JOIN company c ON c.id = ac.company_id
        WHERE a.url = %s
        """,
        (url,),
    )
    return {r[0] for r in rows}


def last_log(source: str):
    """(status, fetched, valid, skipped, inserted, updated, unchanged, failed, error_message)"""
    return fetch_one(
        """
        SELECT status, fetched, valid, skipped, inserted, updated, unchanged, failed, error_message
        FROM collect_log WHERE source = %s ORDER BY id DESC LIMIT 1
        """,
        (source,),
    )


# ── 저장 ──────────────────────────────────────────────


def test_first_save_inserts_article_link_and_success_log(env):
    article = make_article(env, "first")

    result = save([article], make_stats(env["source"]))

    assert counts(result) == (1, 0, 0, 0)
    title, summary, publisher, source, *_rest, updated_at = article_row(article.url)
    assert (title, summary, publisher, source) == (article.title, None, None, env["source"])
    assert updated_at is None
    assert linked_companies(article.url) == {env["company_a"]}
    assert last_log(env["source"])[:8] == ("success", 1, 1, 0, 1, 0, 0, 0)


def test_kst_published_at_is_stored_as_same_instant(env):
    published_kst = datetime(2026, 11, 6, 15, 56, tzinfo=KST)
    article = make_article(env, "kst", published_at=published_kst)

    save([article], make_stats(env["source"]))

    stored = article_row(article.url)[4]
    assert stored == published_kst
    assert stored.astimezone(timezone.utc) == datetime(2026, 11, 6, 6, 56, tzinfo=timezone.utc)


# ── 중복·변경 ─────────────────────────────────────────


def test_same_batch_repeated_is_unchanged_and_keeps_single_row(env):
    article = make_article(env, "repeat")
    save([article], make_stats(env["source"]))

    for _ in range(3):
        result = save([article], make_stats(env["source"]))
        assert counts(result) == (0, 0, 1, 0)

    assert fetch_one("SELECT count(*) FROM news_article WHERE url = %s", (article.url,))[0] == 1
    assert article_row(article.url)[6] is None  # updated_at 그대로 NULL


def test_changed_content_updates_row_and_sets_updated_at(env):
    article = make_article(env, "change")
    save([article], make_stats(env["source"]))

    changed = replace(article, title="수정된 제목", summary="수정된 요약")
    result = save([changed], make_stats(env["source"]))

    assert counts(result) == (0, 1, 0, 0)
    title, summary, *_rest, updated_at = article_row(article.url)
    assert (title, summary) == ("수정된 제목", "수정된 요약")
    assert updated_at is not None


def test_summary_none_to_empty_string_counts_as_change(env):
    article = make_article(env, "summary-none", summary=None)
    save([article], make_stats(env["source"]))

    result = save([replace(article, summary="")], make_stats(env["source"]))

    assert counts(result) == (0, 1, 0, 0)


def test_conflict_keeps_first_source_and_first_timestamps(env):
    first_time = datetime(2026, 11, 1, 9, 0, tzinfo=timezone.utc)
    article = make_article(
        env, "keep-first", published_at=first_time, collected_at=first_time, publisher="원래언론사"
    )
    save([article], make_stats(env["source"]))

    later = first_time + timedelta(days=3)
    from_other_source = replace(
        article,
        source=env["other_source"],
        title="다른 수집원에서 바뀐 제목",
        publisher="다른언론사",
        published_at=later,
        collected_at=later,
    )
    result = save([from_other_source], make_stats(env["other_source"]))

    assert counts(result) == (0, 1, 0, 0)
    title, _summary, publisher, source, published_at, collected_at, _ = article_row(article.url)
    assert title == "다른 수집원에서 바뀐 제목"  # 내용은 갱신
    assert source == env["source"]  # 최초 수집원 유지
    assert publisher == "원래언론사"
    assert published_at == first_time
    assert collected_at == first_time


def test_new_company_link_added_without_content_change(env):
    article = make_article(env, "link")
    save([article], make_stats(env["source"]))

    result = save(
        [replace(article, companies=[env["company_a"], env["company_b"]])],
        make_stats(env["source"]),
    )

    assert counts(result) == (0, 0, 1, 0)
    assert linked_companies(article.url) == {env["company_a"], env["company_b"]}


def test_duplicate_url_inside_one_batch_is_saved_once(env):
    """여러 기업 검색에 같은 기사가 걸려 한 배치에 같은 URL이 두 번 들어오는 경우."""
    first = make_article(env, "dup", companies=[env["company_a"]])
    second = replace(first, companies=[env["company_b"]])

    result = save([first, second], make_stats(env["source"], fetched=2, valid=2))

    assert counts(result) == (1, 0, 1, 0)
    assert fetch_one("SELECT count(*) FROM news_article WHERE url = %s", (first.url,))[0] == 1
    assert linked_companies(first.url) == {env["company_a"], env["company_b"]}


# ── 오류 처리 ─────────────────────────────────────────


def test_unknown_company_is_skipped_but_article_saved(env):
    article = make_article(env, "unknown-company", companies=["존재하지않는기업_xyz", env["company_a"]])

    result = save([article], make_stats(env["source"]))

    assert counts(result) == (1, 0, 0, 0)
    assert linked_companies(article.url) == {env["company_a"]}


def test_failure_rolls_back_whole_batch_and_logs_failed(env):
    ok = make_article(env, "rollback-ok")
    bad = make_article(env, "rollback-bad", source="등록되지_않은_수집원")
    stats = make_stats(env["source"], fetched=2, valid=2)

    result = save([ok, bad], stats)

    assert counts(result) == (0, 0, 0, 2)
    assert article_row(ok.url) is None  # 앞서 들어간 기사도 롤백
    status, *log_counts, error_message = last_log(env["source"])
    assert status == "failed"
    assert tuple(log_counts) == (2, 2, 0, 0, 0, 0, 2)
    assert "Unknown news source" in error_message


def test_collect_errors_with_no_articles_logs_failed(env):
    stats = make_stats(env["source"], fetched=0, valid=0, errors=["A: fetch failed"])

    result = save([], stats)

    assert counts(result) == (0, 0, 0, 0)
    status, *_counts, error_message = last_log(env["source"])
    assert status == "failed"
    assert error_message == "A: fetch failed"


def test_partial_collect_errors_log_partial(env):
    article = make_article(env, "partial")
    stats = make_stats(env["source"], fetched=3, valid=1, skipped=1, errors=["B: fetch failed"])

    save([article], stats)

    status, fetched, valid, skipped, inserted, *_rest = last_log(env["source"])
    assert (status, fetched, valid, skipped, inserted) == ("partial", 3, 1, 1, 1)


# ── 분류 · 키워드 ──────────────────────────────────────


def category_row(url: str):
    """(category, keywords)"""
    return fetch_one("SELECT category, keywords FROM news_article WHERE url = %s", (url,))


def test_save_fills_category_and_keywords_with_enrich_rules(env):
    article = make_article(env, "category", title="신입 공채 일정 공개", summary="하반기 채용 규모 확대")

    save([article], make_stats(env["source"]))

    category, keywords = category_row(article.url)
    assert category == "채용"
    assert keywords[0] == env["company_a"]  # 기업명이 키워드 맨 앞
    assert "공채" in keywords


def test_unmatched_article_falls_back_to_default_category(env):
    article = make_article(env, "default", title="오늘의 날씨", summary="맑음")

    save([article], make_stats(env["source"]))

    assert category_row(article.url)[0] == "기타"


def test_same_content_with_stale_category_is_reclassified(env):
    """분류 규칙이 바뀌었거나 예전 코드로 '기타'로 저장된 기사도 다음 수집에서 새 분류로 바뀐다."""
    article = make_article(env, "stale", title="신입 공채 일정 공개")
    save([article], make_stats(env["source"]))
    with get_connection() as conn, conn.cursor() as cur:
        cur.execute(
            "UPDATE news_article SET category = '기타', keywords = '{}' WHERE url = %s", (article.url,)
        )

    result = save([article], make_stats(env["source"]))

    assert counts(result) == (0, 1, 0, 0)
    assert category_row(article.url)[0] == "채용"
