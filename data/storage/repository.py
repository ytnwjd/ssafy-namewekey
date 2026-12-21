"""저장 진입점.

save(articles, stats) -> SaveResult
  1. content_hash = sha256(JSON [title, summary]) 계산 (summary None과 ""를 구분)
     category · keywords는 consumer.enrich의 규칙 기반 가공으로 채운다 (Flink 경로와 같은 규칙)
  2. INSERT ... ON CONFLICT (url) DO UPDATE ... WHERE content_hash나 category가 다를 때만 갱신
     (분류 규칙을 바꾼 뒤 다시 수집하면 내용이 같은 기사도 새 분류로 바뀐다)
     keywords는 비교하지 않는다. 기업명이 들어가서 기업 연결만 늘어도 바뀌기 때문이다 (갱신될 때 함께 덮어쓴다)
     -> RETURNING (xmax = 0)으로 inserted / updated 구분, 반환 행이 없으면 unchanged
  3. URL 충돌 시 source_id, collected_at, publisher, published_at은 기존 값 유지 (최초 수집 보존)
  4. article_company 매핑은 ON CONFLICT DO NOTHING으로 추가. company에 없는 기업명은 경고 후 건너뜀
  5. 배치 전체를 하나의 트랜잭션으로 저장. 실패 시 전부 롤백하고 failed=len(articles)
  6. 성공/실패와 관계없이 별도 커넥션으로 collect_log에 실행 결과 1행 기록

오류 처리 정책 (저장 쪽):
- DB 연결은 storage.db.get_connection의 재시도 정책을 따른다
- 배치 트랜잭션은 일시적 오류(is_transient_error)일 때만 최대 3회 다시 시도한다
- 제약 위반·알 수 없는 수집원 등 영구 오류는 재시도하지 않는다
- collect_log 기록 자체가 실패하면 애플리케이션 로거에만 남기고 SaveResult는 그대로 반환한다
"""

import hashlib
import json
import logging

from common.models import Article, CollectStats, SaveResult
from consumer.enrich import enrich
from storage import db

logger = logging.getLogger(__name__)

_UPSERT_ARTICLE_SQL = """
INSERT INTO news_article (
    url, source_id, title, summary, publisher,
    published_at, collected_at, content_hash, category, keywords
) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
ON CONFLICT (url) DO UPDATE SET
    title = EXCLUDED.title,
    summary = EXCLUDED.summary,
    content_hash = EXCLUDED.content_hash,
    category = EXCLUDED.category,
    keywords = EXCLUDED.keywords,
    updated_at = now()
WHERE news_article.content_hash IS DISTINCT FROM EXCLUDED.content_hash
   OR news_article.category IS DISTINCT FROM EXCLUDED.category
RETURNING id, (xmax = 0) AS inserted
"""

_INSERT_LOG_SQL = """
INSERT INTO collect_log (
    source, started_at, finished_at, fetched, valid, skipped,
    inserted, updated, unchanged, failed, status, error_message
) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
"""


def save(articles: list[Article], stats: CollectStats) -> SaveResult:
    """기사 배치를 한 트랜잭션으로 upsert하고, 실행 결과를 collect_log에 남긴다."""
    if articles:
        result = _save_batch_with_retry(articles)
    else:
        result = SaveResult(0, 0, 0, 0)

    logger.info(
        "save done: source=%s inserted=%d updated=%d unchanged=%d failed=%d",
        stats.source,
        result.inserted,
        result.updated,
        result.unchanged,
        result.failed,
    )
    _log_collect_run(stats, result)
    return result


def _save_batch_with_retry(articles: list[Article]) -> SaveResult:
    last_exc: Exception | None = None
    for attempt in range(db.MAX_ATTEMPTS):
        try:
            return _save_batch(articles)
        except Exception as exc:
            last_exc = exc
            if db.is_transient_error(exc) and attempt < db.MAX_ATTEMPTS - 1:
                logger.warning(
                    "batch save failed (attempt %d/%d), retrying: %s",
                    attempt + 1,
                    db.MAX_ATTEMPTS,
                    exc,
                )
                db.backoff_sleep(attempt)
                continue
            break

    logger.error("batch save failed, rolled back %d articles: %s", len(articles), last_exc)
    return SaveResult(0, 0, 0, len(articles), [f"save failed: {last_exc}"])


def _save_batch(articles: list[Article]) -> SaveResult:
    """한 번의 트랜잭션 시도. 예외가 나면 전부 롤백되고 예외를 그대로 던진다."""
    inserted = updated = unchanged = 0
    source_ids: dict[str, int] = {}
    company_ids: dict[str, int | None] = {}

    conn = db.get_connection()
    with db.transaction(conn) as cur:
        for article in articles:
            source_id = _lookup_source_id(cur, article.source, source_ids)
            # 예외를 던지지 않는다. 가공에 실패하면 category="기타", keywords=[]
            enriched = enrich(article.title, article.summary, article.companies)

            cur.execute(
                _UPSERT_ARTICLE_SQL,
                (
                    article.url,
                    source_id,
                    article.title,
                    article.summary,
                    article.publisher,
                    article.published_at,
                    article.collected_at,
                    _content_hash(article.title, article.summary),
                    enriched.category,
                    enriched.keywords,
                ),
            )
            row = cur.fetchone()
            if row is None:
                # 내용이 같아 UPDATE가 생략됨 -> 기업 연결을 위해 기존 id 조회
                cur.execute("SELECT id FROM news_article WHERE url = %s", (article.url,))
                article_id = cur.fetchone()[0]
                unchanged += 1
            else:
                article_id, was_inserted = row
                if was_inserted:
                    inserted += 1
                else:
                    updated += 1

            for company_name in dict.fromkeys(article.companies):
                company_id = _lookup_company_id(cur, company_name, company_ids)
                if company_id is None:
                    continue
                cur.execute(
                    """
                    INSERT INTO article_company (article_id, company_id)
                    VALUES (%s, %s)
                    ON CONFLICT (article_id, company_id) DO NOTHING
                    """,
                    (article_id, company_id),
                )

    return SaveResult(inserted, updated, unchanged, 0)


def _lookup_source_id(cur, source_name: str, cache: dict[str, int]) -> int:
    if source_name not in cache:
        cur.execute("SELECT id FROM news_source WHERE name = %s", (source_name,))
        row = cur.fetchone()
        if row is None:
            raise ValueError(f"Unknown news source: {source_name!r} (register it in news_source)")
        cache[source_name] = row[0]
    return cache[source_name]


def _lookup_company_id(cur, company_name: str, cache: dict[str, int | None]) -> int | None:
    if company_name not in cache:
        cur.execute("SELECT id FROM company WHERE name = %s", (company_name,))
        row = cur.fetchone()
        if row is None:
            logger.warning("unknown company skipped: %r", company_name)
        cache[company_name] = row[0] if row else None
    return cache[company_name]


def _content_hash(title: str, summary: str | None) -> str:
    """title + summary 기준 SHA-256. summary None과 ""를 다른 값으로 취급한다."""
    content = json.dumps([title, summary], ensure_ascii=False)
    return hashlib.sha256(content.encode("utf-8")).hexdigest()


def _run_status(stats: CollectStats, result: SaveResult) -> str:
    if result.failed > 0:
        return "failed"
    saved = result.inserted + result.updated + result.unchanged
    if stats.errors and saved == 0:
        return "failed"
    if stats.errors or stats.skipped > 0:
        return "partial"
    return "success"


def _log_collect_run(stats: CollectStats, result: SaveResult) -> None:
    """collect_log에 1행 기록. 배치 롤백과 무관하도록 별도 커넥션·트랜잭션을 쓴다."""
    errors = [*stats.errors, *result.errors]
    params = (
        stats.source,
        stats.started_at,
        stats.finished_at,
        stats.fetched,
        stats.valid,
        stats.skipped,
        result.inserted,
        result.updated,
        result.unchanged,
        result.failed,
        _run_status(stats, result),
        "; ".join(errors) if errors else None,
    )
    try:
        conn = db.get_connection()
        with db.transaction(conn) as cur:
            cur.execute(_INSERT_LOG_SQL, params)
    except Exception:
        logger.exception("Could not write collect_log for source=%s", stats.source)
