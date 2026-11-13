"""Backfill missing/failed pgvector embeddings without holding DB transactions during API calls.

Run from ``data/`` with ``python -m scripts.backfill_embeddings``. The scan uses
an ID keyset bounded by the maximum eligible ID captured at startup, so failed
rows are not selected repeatedly during the same invocation and newly eligible
rows are left for the next run.
"""

from __future__ import annotations

import argparse
import json
import math
import logging
from dataclasses import dataclass
from typing import Callable

from consumer import embedding
from consumer.sink import VECTOR_DIM

logger = logging.getLogger(__name__)

_TARGET_WHERE = "(embedding IS NULL OR embedding_status IN ('pending', 'failed'))"
_SELECT_BATCH_SQL = f"""
SELECT id, url, title, summary, content_hash
FROM news_article
WHERE {_TARGET_WHERE} AND id > %s AND id <= %s
ORDER BY id
LIMIT %s
"""
_COUNT_SQL = f"SELECT count(*) FROM news_article WHERE {_TARGET_WHERE}"
_SNAPSHOT_SQL = f"""
SELECT count(*), max(id)
FROM news_article
WHERE {_TARGET_WHERE}
"""
_SUCCESS_UPDATE_SQL = f"""
UPDATE news_article
SET embedding = %s::vector,
    embedding_model = %s,
    embedding_status = 'done'
WHERE id = %s
  AND content_hash = %s
  AND {_TARGET_WHERE}
"""
_FAILURE_UPDATE_SQL = f"""
UPDATE news_article
SET embedding = NULL,
    embedding_model = NULL,
    embedding_status = 'failed'
WHERE id = %s
  AND content_hash = %s
  AND {_TARGET_WHERE}
"""


@dataclass
class BackfillStats:
    target_at_start: int
    scheduled: int
    succeeded: int = 0
    failed: int = 0
    skipped: int = 0
    remaining: int = 0


def _target_snapshot() -> tuple[int, int | None]:
    from storage.db import get_connection

    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(_SNAPSHOT_SQL)
            count, max_id = cur.fetchone()
    return count, max_id


def _count_targets() -> int:
    from storage.db import get_connection

    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(_COUNT_SQL)
            return cur.fetchone()[0]


def _fetch_batch(after_id: int, through_id: int, batch_size: int) -> list[tuple]:
    from storage.db import get_connection

    # The connection is closed before the caller makes any embedding request.
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(_SELECT_BATCH_SQL, (after_id, through_id, batch_size))
            return cur.fetchall()


def _vector_literal(vector: object, expected_dim: int) -> str:
    if not isinstance(vector, (list, tuple)) or len(vector) != expected_dim:
        actual = len(vector) if isinstance(vector, (list, tuple)) else type(vector).__name__
        raise ValueError(f"embedding must contain {expected_dim} values (got {actual})")
    values = []
    for index, item in enumerate(vector):
        if isinstance(item, bool) or not isinstance(item, (int, float)):
            raise ValueError(f"embedding[{index}] must be a finite number")
        number = float(item)
        if not math.isfinite(number):
            raise ValueError(f"embedding[{index}] must be a finite number")
        values.append(repr(number))
    return "[" + ",".join(values) + "]"


def _conditional_update(sql: str, params: tuple) -> bool:
    """Apply one conditional update using storage.db transient retry policy."""
    from storage import db

    for attempt in range(db.MAX_ATTEMPTS):
        conn = db.get_connection()
        try:
            with db.transaction(conn) as cur:
                cur.execute(sql, params)
                updated = cur.rowcount == 1
            return updated
        except Exception as exc:
            if db.is_transient_error(exc) and attempt < db.MAX_ATTEMPTS - 1:
                logger.warning(
                    "backfill DB update failed (attempt %d/%d), retrying: %s",
                    attempt + 1,
                    db.MAX_ATTEMPTS,
                    exc,
                )
                db.backoff_sleep(attempt)
                continue
            raise
    raise AssertionError("unreachable")


def _mark_failed(row: tuple) -> bool:
    article_id, _url, _title, _summary, content_hash = row
    return _conditional_update(_FAILURE_UPDATE_SQL, (article_id, content_hash))


def _store_success(row: tuple, vector: str, model: str) -> bool:
    article_id, _url, _title, _summary, content_hash = row
    return _conditional_update(
        _SUCCESS_UPDATE_SQL,
        (vector, model, article_id, content_hash),
    )


def run_backfill(
    *,
    dry_run: bool = False,
    limit: int | None = None,
    batch_size: int = embedding.BATCH_SIZE,
    embed_fn: Callable[[list[str]], list[list[float]]] | None = None,
    model_name_fn: Callable[[], str] | None = None,
    expected_dim: int = VECTOR_DIM,
) -> BackfillStats:
    if limit is not None and limit < 1:
        raise ValueError("limit must be a positive integer")
    if batch_size < 1:
        raise ValueError("batch_size must be a positive integer")
    if expected_dim != VECTOR_DIM:
        raise ValueError(
            f"EMBEDDING_DIM={expected_dim} does not match database vector({VECTOR_DIM})"
        )

    target_at_start, max_id = _target_snapshot()
    scheduled = min(target_at_start, limit) if limit is not None else target_at_start
    stats = BackfillStats(target_at_start=target_at_start, scheduled=scheduled)

    if dry_run:
        stats.remaining = _count_targets()
        return stats
    if not scheduled or max_id is None:
        stats.remaining = _count_targets()
        return stats

    if embed_fn is None or model_name_fn is None:
        client = embedding.default_client()
        if client.dim != VECTOR_DIM:
            raise ValueError(
                f"configured embedding dimension {client.dim} does not match database vector({VECTOR_DIM})"
            )
        embed_fn = embed_fn or client.embed
        model_name_fn = model_name_fn or (lambda: client.model)
    model = model_name_fn()
    if not isinstance(model, str) or not model.strip():
        raise ValueError("embedding model name must be non-empty")

    after_id = 0
    processed = 0
    while processed < scheduled:
        rows = _fetch_batch(after_id, max_id, min(batch_size, scheduled - processed))
        if not rows:
            # Concurrent workers may have completed every remaining candidate.
            break
        after_id = rows[-1][0]
        processed += len(rows)
        texts = [embedding.embedding_text(row[2], row[3]) for row in rows]

        try:
            vectors = embed_fn(texts)
            if not isinstance(vectors, (list, tuple)) or len(vectors) != len(rows):
                raise ValueError(f"expected {len(rows)} vectors, got {len(vectors) if isinstance(vectors, (list, tuple)) else type(vectors).__name__}")
            batch_error: Exception | None = None
        except Exception as exc:
            # A failed API batch leaves rows eligible for a later invocation.
            vectors = [None] * len(rows)
            batch_error = exc

        for row, vector in zip(rows, vectors):
            try:
                if batch_error is not None:
                    raise batch_error
                literal = _vector_literal(vector, expected_dim)
            except Exception as exc:
                if _mark_failed(row):
                    stats.failed += 1
                    logger.warning("embedding backfill failed for article id=%s: %s", row[0], exc)
                else:
                    stats.skipped += 1
                continue

            if _store_success(row, literal, model):
                stats.succeeded += 1
            else:
                # Content changed or another job completed the embedding meanwhile.
                stats.skipped += 1

    stats.remaining = _count_targets()
    return stats


def _positive_int(value: str) -> int:
    number = int(value)
    if number < 1:
        raise argparse.ArgumentTypeError("must be a positive integer")
    return number


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Backfill pending/failed article embeddings")
    parser.add_argument("--dry-run", action="store_true", help="count eligible rows without API calls or writes")
    parser.add_argument("--limit", type=_positive_int, help="maximum number of articles to attempt")
    parser.add_argument(
        "--batch-size",
        type=_positive_int,
        default=embedding.BATCH_SIZE,
        help=f"articles per embedding request (default: {embedding.BATCH_SIZE})",
    )
    args = parser.parse_args(argv)

    stats = run_backfill(dry_run=args.dry_run, limit=args.limit, batch_size=args.batch_size)
    print(json.dumps(stats.__dict__, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
