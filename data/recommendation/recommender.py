"""기사와 평가 시각을 기준으로 관련 뉴스를 계산하고 한 트랜잭션에서 교체한다."""

import math
import os
from collections import Counter
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from psycopg.types.json import Jsonb
from storage.db import get_connection, transaction

from recommendation import features

DEFAULT_TOP_N = 5
MAX_TOP_N = 32767
UTC = timezone(timedelta(0))

# Both pools and the base are read in one statement, with one MVCC snapshot.
# The extra arithmetic requests exact distance sorting, including ties at the
# 50th row. An HNSW scan can return a different or shorter set under filters.
_READ_SQL = """
WITH base AS MATERIALIZED (
    SELECT id, title, summary, category, keywords, published_at, collected_at,
           embedding,
           (embedding_status = 'done' AND embedding IS NOT NULL
            AND (embedding <#> embedding) < 0) IS TRUE AS usable
    FROM news_article
    WHERE id = %(article_id)s
), eligible AS NOT MATERIALIZED (
    SELECT id, embedding, published_at
    FROM news_article
    WHERE id <> %(article_id)s
      AND embedding_status = 'done' AND embedding IS NOT NULL
      AND published_at <= %(as_of)s AND collected_at <= %(as_of)s
      AND EXISTS (
          SELECT FROM base WHERE usable
              AND published_at <= %(as_of)s AND collected_at <= %(as_of)s
      )
), semantic AS (
    SELECT id FROM eligible
    ORDER BY (embedding <=> (SELECT embedding FROM base)) + 0, id
    LIMIT 50
), recent AS (
    SELECT id FROM eligible
    WHERE published_at > %(as_of)s - interval '720 hours'
    ORDER BY published_at DESC, id
    LIMIT 200
), selected AS (
    SELECT id FROM semantic
    UNION
    SELECT id FROM recent
    UNION
    SELECT id FROM base
)
SELECT a.id, a.title, a.summary, a.category, a.keywords, a.published_at, a.collected_at,
       ARRAY(SELECT ac.company_id FROM article_company ac WHERE ac.article_id = a.id),
       CASE WHEN a.id <> %(article_id)s
            THEN 1 - (a.embedding <=> (SELECT embedding FROM base))
       END AS similarity,
       COALESCE((SELECT usable FROM base WHERE id = a.id), false) AS base_usable
FROM selected
JOIN news_article a USING (id)
"""

_LOCK_SQL = """
SELECT pg_advisory_xact_lock(hashtextextended(
    'related_news:' || %(article_id)s::integer::text || ':' ||
    extract(epoch FROM %(as_of)s::timestamptz)::text, 0))
"""
_RUN_KEY = "base_article_id = %s AND evaluated_at = %s"

_INSERT_RUN = """
INSERT INTO related_news_run (
    base_article_id, evaluated_at, status, candidate_count, result_count,
    excluded_counts, error_message, computed_at
) VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
"""
_INSERT_RESULT = """
INSERT INTO related_news (
    base_article_id, evaluated_at, rank, related_article_id, score,
    score_semantic, score_company, score_skill, score_keyword,
    score_title, score_category, score_recency, score_time_gap, computed_at
) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
"""


@dataclass(frozen=True)
class Recommendation:
    rank: int
    related_article_id: int
    score: features.ScoreBreakdown


@dataclass(frozen=True)
class RunResult:
    base_article_id: int
    evaluated_at: datetime
    computed_at: datetime
    status: str
    candidate_count: int
    excluded_counts: dict[str, int]
    recommendations: tuple[Recommendation, ...]
    error_message: str = ""

    @property
    def result_count(self):
        return len(self.recommendations)


def validate_top_n(top_n):
    if type(top_n) is not int or not 1 <= top_n <= MAX_TOP_N:
        raise ValueError(f"top_n must be an integer between 1 and {MAX_TOP_N}")
    return top_n


def _article(row, skill_patterns):
    article_id, title, summary, category, keywords, published_at, collected_at, companies = row[:8]
    summary = summary or ""
    return features.Article(
        article_id, title, summary, category, tuple(keywords), published_at, collected_at,
        frozenset(companies), features.extract_skills(f"{title} {summary}", skill_patterns),
    )


def _calculate(rows, article_id, as_of, top_n, skill_patterns):
    computed_at = datetime.now(UTC)
    by_id = {row[0]: row for row in rows}
    base_row = by_id.pop(article_id, None)
    error = ""
    if base_row is None:
        error = "article_not_found"
    elif not base_row[9]:
        # A zero vector is unusable for cosine similarity.
        error = "embedding_missing"
    elif max(base_row[5], base_row[6]) > as_of:
        error = "future_article"

    if error:
        return RunResult(article_id, as_of, computed_at, "input_error", 0, {}, (), error)

    if skill_patterns is None:
        skill_patterns = load_skill_patterns()
    base = _article(base_row, skill_patterns)
    excluded = Counter()
    kept = []
    for row in by_id.values():
        candidate = _article(row, skill_patterns)
        similarity = row[8]
        # Treat undefined similarity as below threshold, preserving exclusion precedence.
        if similarity is None or not math.isfinite(similarity):
            similarity = 0.0
        breakdown = features.score(base, candidate, as_of, similarity)
        reason = features.is_excluded(base, candidate, breakdown, as_of)
        if reason:
            excluded[reason] += 1
        else:
            kept.append((candidate, breakdown))

    kept.sort(key=lambda pair: features.rank_key(*pair))
    recommendations = tuple(
        Recommendation(rank, candidate.id, breakdown)
        for rank, (candidate, breakdown) in enumerate(kept[:top_n], start=1)
    )
    return RunResult(
        article_id, as_of, computed_at, "ok" if recommendations else "empty",
        len(by_id), dict(excluded), recommendations,
    )


def load_skill_patterns():
    path = os.environ.get("NEWS_BATCH_SKILLS_PATH")
    return features.load_skill_patterns(path) if path else features.load_skill_patterns()


def _save(cur, result):
    key = (result.base_article_id, result.evaluated_at)
    if result.status == "input_error":
        cur.execute(f"SELECT status FROM related_news_run WHERE {_RUN_KEY}", key)
        previous = cur.fetchone()
        if previous and previous[0] in {"ok", "empty"}:
            return

    cur.execute(f"DELETE FROM related_news_run WHERE {_RUN_KEY}", key)
    cur.execute(_INSERT_RUN, (
        *key, result.status, result.candidate_count, result.result_count,
        Jsonb(result.excluded_counts), result.error_message, result.computed_at,
    ))
    if result.recommendations:
        cur.executemany(_INSERT_RESULT, [
            (
                *key, item.rank, item.related_article_id, item.score.total,
                item.score.semantic, item.score.company, item.score.skill, item.score.keyword,
                item.score.title, item.score.category, item.score.recency, item.score.time_gap,
                result.computed_at,
            )
            for item in result.recommendations
        ])


def recommend(article_id, as_of, top_n=DEFAULT_TOP_N, *, dry_run=False, skill_patterns=None):
    """추천을 한 번 실행한다. 입력 오류는 결과에 담고 실행 예외는 호출자에게 전달한다."""
    validate_top_n(top_n)
    if type(article_id) is not int or not -(2**31) <= article_id < 2**31:
        raise ValueError("article_id must fit PostgreSQL integer")
    if as_of.utcoffset() is None:
        raise ValueError("as_of must include a timezone")
    as_of = as_of.astimezone(UTC)
    params = {"article_id": article_id, "as_of": as_of}
    with transaction(get_connection()) as cur:
        if dry_run:
            cur.execute("SET TRANSACTION READ ONLY")
        else:
            # READ COMMITTED takes a fresh snapshot after any wait on the key lock.
            cur.execute("SET TRANSACTION ISOLATION LEVEL READ COMMITTED")
            cur.execute(_LOCK_SQL, params)
        cur.execute(_READ_SQL, params)
        result = _calculate(cur.fetchall(), article_id, as_of, top_n, skill_patterns)
        if not dry_run:
            _save(cur, result)
    return result
