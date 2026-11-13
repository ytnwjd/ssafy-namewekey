"""Transactional PostgreSQL sink for B-03 article processing results.

Each ``invoke`` commits one article and its company links in one transaction.
An exception escapes to Flink so the checkpoint is not acknowledged and the
Kafka event can be replayed. URL UPSERTs make post-commit replay idempotent.
"""

from __future__ import annotations

import hashlib
import json
import logging
import math
import os
from datetime import datetime
from typing import Any

from common import message

logger = logging.getLogger(__name__)
VECTOR_DIM = 1536
CHANGE_TYPES = {
    "created",
    "content_updated",
    "companies_added",
    "companies_changed",
}

_UPSERT_ENRICHED_SQL = """
INSERT INTO news_article (
    url, source_id, title, summary, publisher, published_at, collected_at,
    content_hash, category, keywords, embedding, embedding_model, embedding_status
) VALUES (
    %(url)s, %(source_id)s, %(title)s, %(summary)s, %(publisher)s,
    %(published_at)s, %(collected_at)s, %(content_hash)s, %(category)s,
    %(keywords)s, %(embedding)s::vector, %(embedding_model)s, %(embedding_status)s
)
ON CONFLICT (url) DO UPDATE SET
    title = EXCLUDED.title,
    summary = EXCLUDED.summary,
    content_hash = EXCLUDED.content_hash,
    updated_at = CASE
        WHEN news_article.content_hash IS DISTINCT FROM EXCLUDED.content_hash THEN now()
        ELSE news_article.updated_at
    END,
    category = EXCLUDED.category,
    keywords = EXCLUDED.keywords,
    embedding = CASE
        WHEN %(embedding_action)s = 'preserve' THEN news_article.embedding
        WHEN EXCLUDED.embedding_status = 'done' THEN EXCLUDED.embedding
        WHEN EXCLUDED.embedding_status = 'failed'
          AND news_article.content_hash = EXCLUDED.content_hash
          AND news_article.embedding IS NOT NULL
          AND news_article.embedding_status = 'done'
            THEN news_article.embedding
        ELSE NULL
    END,
    embedding_model = CASE
        WHEN %(embedding_action)s = 'preserve' THEN news_article.embedding_model
        WHEN EXCLUDED.embedding_status = 'done' THEN EXCLUDED.embedding_model
        WHEN EXCLUDED.embedding_status = 'failed'
          AND news_article.content_hash = EXCLUDED.content_hash
          AND news_article.embedding IS NOT NULL
          AND news_article.embedding_status = 'done'
            THEN news_article.embedding_model
        ELSE NULL
    END,
    embedding_status = CASE
        WHEN %(embedding_action)s = 'preserve' THEN news_article.embedding_status
        WHEN EXCLUDED.embedding_status = 'done' THEN 'done'
        WHEN EXCLUDED.embedding_status = 'failed'
          AND news_article.content_hash = EXCLUDED.content_hash
          AND news_article.embedding IS NOT NULL
          AND news_article.embedding_status = 'done'
            THEN news_article.embedding_status
        ELSE 'failed'
    END
RETURNING id
"""


def _content_hash(title: str, summary: str | None) -> str:
    encoded = json.dumps([title, summary], ensure_ascii=False).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _vector_literal(value: Any, expected_dim: int) -> str:
    if not isinstance(value, list) or len(value) != expected_dim:
        actual = len(value) if isinstance(value, list) else type(value).__name__
        raise ValueError(f"embedding must contain {expected_dim} values (got {actual})")
    numbers: list[str] = []
    for index, item in enumerate(value):
        if isinstance(item, bool) or not isinstance(item, (int, float)):
            raise ValueError(f"embedding[{index}] must be a finite number")
        number = float(item)
        if not math.isfinite(number):
            raise ValueError(f"embedding[{index}] must be a finite number")
        numbers.append(repr(number))
    return "[" + ",".join(numbers) + "]"


def prepare_result(value: str | bytes | dict, expected_dim: int = VECTOR_DIM) -> dict | None:
    """Validate B-03's JSON sink contract and normalize PostgreSQL values.

    Returns None for observability-only ``save_required=false`` records.
    """
    if expected_dim != VECTOR_DIM:
        raise ValueError(
            f"EMBEDDING_DIM={expected_dim} does not match the database vector({VECTOR_DIM}) schema"
        )
    if isinstance(value, bytes):
        value = value.decode("utf-8")
    if isinstance(value, str):
        value = json.loads(value)
    if not isinstance(value, dict):
        raise ValueError("sink result must be a JSON object")
    if type(value.get("save_required")) is not bool:
        raise ValueError("save_required must be a boolean")
    if not value["save_required"]:
        return None

    required = (
        "change_type", "article_id", "url", "content_hash", "source", "title",
        "summary", "publisher", "published_at", "collected_at", "companies",
        "category", "keywords", "embedding_action", "embedding_status", "embedding",
    )
    missing = [field for field in required if field not in value]
    if missing:
        raise ValueError(f"missing B-03 sink fields: {', '.join(missing)}")
    if value["change_type"] not in CHANGE_TYPES:
        raise ValueError(f"unsupported change_type: {value['change_type']!r}")
    if not isinstance(value["url"], str) or not value["url"].startswith(("http://", "https://")):
        raise ValueError("url must be an http(s) URL")
    if value["article_id"] != message.make_article_id(value["url"]):
        raise ValueError("article_id does not match sha256(url)")
    if not isinstance(value["title"], str) or not value["title"].strip():
        raise ValueError("title must be a non-empty string")
    if value["summary"] is not None and not isinstance(value["summary"], str):
        raise ValueError("summary must be a string or null")
    if value["publisher"] is not None and not isinstance(value["publisher"], str):
        raise ValueError("publisher must be a string or null")
    if not isinstance(value["source"], str) or not message.is_valid_source(value["source"]):
        raise ValueError("source must be naver_news or rss_*")
    for field in ("companies", "keywords"):
        if not isinstance(value[field], list) or not all(isinstance(item, str) for item in value[field]):
            raise ValueError(f"{field} must be a list of strings")
    if not isinstance(value["category"], str) or not value["category"]:
        raise ValueError("category must be a non-empty string")
    if value["content_hash"] != _content_hash(value["title"], value["summary"]):
        raise ValueError("content_hash does not match title and summary")

    action = value["embedding_action"]
    status = value["embedding_status"]
    vector: str | None = None
    model: str | None = None
    if action == "preserve":
        if status != "not_run" or value["embedding"] is not None:
            raise ValueError("preserve requires embedding_status=not_run and embedding=null")
        # A new DB row receiving preserve has no vector yet; use pending so B-05 can find it.
        db_status = "pending"
    elif action == "replace" and status == "done":
        vector = _vector_literal(value["embedding"], expected_dim)
        model = value.get("embedding_model")
        if not isinstance(model, str) or not model.strip():
            raise ValueError("a successful embedding requires embedding_model")
        db_status = "done"
    elif action == "replace" and status == "failed":
        if value["embedding"] is not None:
            raise ValueError("failed embedding must not include a vector")
        db_status = "failed"
    else:
        raise ValueError(f"unsupported embedding action/status: {action!r}/{status!r}")

    return {
        **value,
        "published_at_value": message.parse_time(value["published_at"]),
        "collected_at_value": message.parse_time(value["collected_at"]),
        "embedding_literal": vector,
        "embedding_model_value": model,
        "embedding_status_value": db_status,
    }


def persist_result(value: str | bytes | dict) -> bool:
    """Commit an enriched article and its company links atomically.

    Transient failures are retried using storage.db's policy. Any final failure
    is raised so Flink fails the sink task and does not complete the checkpoint.
    """
    expected_dim = int(os.getenv("EMBEDDING_DIM", str(VECTOR_DIM)))
    prepared = prepare_result(value, expected_dim=expected_dim)
    if prepared is None:
        return False

    from storage import db, repository

    for attempt in range(db.MAX_ATTEMPTS):
        try:
            _persist_transaction(prepared, db, repository)
            return True
        except Exception as exc:
            if db.is_transient_error(exc) and attempt < db.MAX_ATTEMPTS - 1:
                logger.warning(
                    "stream DB write failed (attempt %d/%d), retrying: %s",
                    attempt + 1,
                    db.MAX_ATTEMPTS,
                    exc,
                )
                db.backoff_sleep(attempt)
                continue
            logger.exception("stream DB write failed for url=%s", prepared["url"])
            raise
    raise AssertionError("unreachable")


def _persist_transaction(prepared: dict, db, repository) -> None:
    source_ids: dict[str, int] = {}
    company_ids: dict[str, int | None] = {}
    conn = db.get_connection()
    with db.transaction(conn) as cur:
        source_id = repository._lookup_source_id(cur, prepared["source"], source_ids)
        params = {
            "url": prepared["url"],
            "source_id": source_id,
            "title": prepared["title"],
            "summary": prepared["summary"],
            "publisher": prepared["publisher"],
            "published_at": prepared["published_at_value"],
            "collected_at": prepared["collected_at_value"],
            "content_hash": prepared["content_hash"],
            "category": prepared["category"],
            "keywords": prepared["keywords"],
            "embedding": prepared["embedding_literal"],
            "embedding_model": prepared["embedding_model_value"],
            "embedding_status": prepared["embedding_status_value"],
            "embedding_action": prepared["embedding_action"],
        }
        cur.execute(_UPSERT_ENRICHED_SQL, params)
        row = cur.fetchone()
        if row is None:
            raise RuntimeError("enriched article UPSERT returned no article id")
        article_id = row[0]

        # Match storage.repository.save(): company links are additive and unique.
        # B-04 deliberately does not delete links on companies_changed events.
        for company_name in dict.fromkeys(prepared["companies"]):
            company_id = repository._lookup_company_id(cur, company_name, company_ids)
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


class PostgreSQLPersistenceMap:
    """Persist one stream value synchronously before passing it to a terminal sink.

    PyFlink 1.19's SinkFunction is a wrapper for a Java SinkFunction and cannot
    be subclassed as a Python user function. A normal Python map callable keeps
    the transactional repository logic in Python; exceptions fail the Flink
    operator and trigger checkpoint recovery.
    """

    def __call__(self, value: str) -> str:
        persist_result(value)
        return value


def create_postgres_persistence_map():
    return PostgreSQLPersistenceMap()
