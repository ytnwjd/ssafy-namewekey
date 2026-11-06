"""Run storage integration checks against the configured PostgreSQL database.

This script writes uniquely named synthetic verification rows. It never drops
the database, schema, Compose volume, or any existing project data.
"""

from dataclasses import replace
from datetime import datetime, timezone
from uuid import uuid4
from zoneinfo import ZoneInfo

from common.models import Article, CollectStats
from storage.db import get_connection
from storage.repository import save


def make_stats(started_at: datetime, *, fetched: int = 1, valid: int = 1) -> CollectStats:
    return CollectStats(
        source="naver_news",
        started_at=started_at,
        finished_at=datetime.now(timezone.utc),
        fetched=fetched,
        valid=valid,
        skipped=0,
    )


def check(condition: bool, message: str) -> None:
    if not condition:
        raise AssertionError(message)
    print(f"PASS {message}")


def main() -> None:
    run_id = uuid4().hex
    source_name = "naver_news"
    url = f"https://storage-verification.invalid/{run_id}"
    company_a = f"저장검증기업A-{run_id[:8]}"
    company_b = f"저장검증기업B-{run_id[:8]}"
    failing_url = f"https://storage-verification.invalid/{run_id}/force-failure"
    trigger_name = f"storage_verify_fail_{run_id}"
    function_name = f"storage_verify_fail_fn_{run_id}"

    with get_connection() as conn:
        with conn.cursor() as cur:
            with conn.transaction():
                cur.execute(
                    """
                    INSERT INTO news_source (name, type, base_url)
                    VALUES (%s, 'api', 'https://example.invalid')
                    ON CONFLICT (name) DO NOTHING
                    """,
                    (source_name,),
                )
                cur.execute("INSERT INTO company (name) VALUES (%s), (%s)", (company_a, company_b))

    started_at = datetime.now(timezone.utc)
    published_at = started_at.astimezone(timezone.utc)
    article = Article(
        url=url,
        source=source_name,
        title="저장 검증 기사",
        summary=None,
        publisher=None,
        published_at=published_at,
        collected_at=started_at,
        companies=[company_a],
    )

    result = save([article], make_stats(started_at))
    check((result.inserted, result.updated, result.unchanged, result.failed) == (1, 0, 0, 0), "initial article insert")

    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT a.id, a.content_hash, a.updated_at, c.name,
                       a.published_at AT TIME ZONE 'Asia/Seoul',
                       a.collected_at AT TIME ZONE 'Asia/Seoul',
                       a.summary, a.publisher
                FROM news_article a
                JOIN article_company ac ON ac.article_id = a.id
                JOIN company c ON c.id = ac.company_id
                WHERE a.url = %s
                """,
                (url,),
            )
            initial_row = cur.fetchone()
            check(initial_row is not None and initial_row[3] == company_a, "SQL joins saved article to its company")
            check(initial_row[2] is None, "first insert leaves updated_at NULL")
            check(initial_row[6] is None and initial_row[7] is None, "missing summary and publisher are stored as NULL")
            expected_kst = published_at.astimezone(ZoneInfo("Asia/Seoul")).replace(tzinfo=None)
            check(initial_row[4] == expected_kst, "published timestamp is displayed in KST")

    for repeat_number in range(1, 4):
        result = save([article], make_stats(datetime.now(timezone.utc)))
        check(
            (result.inserted, result.updated, result.unchanged, result.failed) == (0, 0, 1, 0),
            f"identical batch repeat {repeat_number} is unchanged",
        )
        with get_connection() as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT updated_at FROM news_article WHERE url = %s", (url,))
                check(cur.fetchone()[0] is None, "unchanged content keeps updated_at NULL")

    changed_article = replace(article, title="저장 검증 기사 수정", summary="수정된 요약")
    result = save([changed_article], make_stats(datetime.now(timezone.utc)))
    check((result.inserted, result.updated, result.unchanged, result.failed) == (0, 1, 0, 0), "changed title and summary update existing row")
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT title, summary, updated_at FROM news_article WHERE url = %s", (url,))
            changed_row = cur.fetchone()
            check(changed_row[0] == changed_article.title and changed_row[1] == changed_article.summary, "changed title and summary are persisted")
            check(changed_row[2] is not None, "changed content sets updated_at")

    updated_article = replace(changed_article, companies=[company_a, company_b])
    result = save([updated_article], make_stats(datetime.now(timezone.utc)))
    check((result.inserted, result.updated, result.unchanged, result.failed) == (0, 0, 1, 0), "new company match does not update article content")
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT count(*) FROM article_company ac JOIN news_article a ON a.id = ac.article_id WHERE a.url = %s", (url,))
            check(cur.fetchone()[0] == 2, "new article-company link is added without duplicating the existing link")

    with get_connection() as conn:
        with conn.transaction():
            with conn.cursor() as cur:
                cur.execute(
                    f"""
                    CREATE FUNCTION {function_name}() RETURNS trigger LANGUAGE plpgsql AS $$
                    BEGIN
                        IF NEW.url = '{failing_url}' THEN
                            RAISE EXCEPTION 'forced storage verification failure' USING ERRCODE = 'P0001';
                        END IF;
                        RETURN NEW;
                    END
                    $$
                    """
                )
                cur.execute(
                    f"CREATE TRIGGER {trigger_name} BEFORE INSERT OR UPDATE ON news_article "
                    f"FOR EACH ROW EXECUTE FUNCTION {function_name}()"
                )

    before_failure = Article(
        url=f"{url}/must-rollback",
        source=source_name,
        title="트랜잭션에서 먼저 들어간 뒤 롤백될 기사",
        summary=None,
        publisher=None,
        published_at=published_at,
        collected_at=datetime.now(timezone.utc),
        companies=[company_a],
    )
    forced_failure = replace(before_failure, url=failing_url, title="강제 오류 기사")
    failure_started_at = datetime.now(timezone.utc)
    try:
        result = save(
            [before_failure, forced_failure],
            make_stats(failure_started_at, fetched=2, valid=2),
        )
    finally:
        with get_connection() as conn:
            with conn.transaction():
                with conn.cursor() as cur:
                    cur.execute(f"DROP TRIGGER IF EXISTS {trigger_name} ON news_article")
                    cur.execute(f"DROP FUNCTION IF EXISTS {function_name}()")
    check((result.inserted, result.updated, result.unchanged, result.failed) == (0, 0, 0, 2), "forced database error rolls back the whole batch")

    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT count(*) FROM news_article WHERE url IN (%s, %s)", (before_failure.url, failing_url))
            check(cur.fetchone()[0] == 0, "no article from the rolled-back batch remains")
            cur.execute(
                """
                SELECT status, inserted, updated, unchanged, failed, error_message
                FROM collect_log WHERE source = %s AND started_at = %s
                """,
                (source_name, failure_started_at),
            )
            log_row = cur.fetchone()
            check(log_row is not None, "failed batch has an independently committed collect_log row")
            check(log_row[:5] == ("failed", 0, 0, 0, 2), "failure log counts contain no rolled-back insert")
            check("forced storage verification failure" in log_row[5], "failure log contains the database error")

    print(f"VERIFICATION_URL {url}")
    print(f"VERIFICATION_COMPANIES {company_a}, {company_b}")
    print(f"FORCED_FAILURE_URL {failing_url}")


if __name__ == "__main__":
    main()
