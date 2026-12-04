"""평가 시각 기준 최근 7일 동안 수집된 기사의 관련 뉴스를 갱신한다."""

import argparse
import logging
import time
from collections import Counter
from datetime import timedelta

from storage.db import get_connection, transaction

from recommendation.recommender import DEFAULT_TOP_N, load_skill_patterns, recommend
from recommendation.run_recommendation import parse_as_of, parse_top_n

LOG = logging.getLogger(__name__)


def refresh(as_of, top_n=DEFAULT_TOP_N):
    started = time.monotonic()
    with transaction(get_connection()) as cur:
        cur.execute("""
            SELECT id FROM news_article
            WHERE collected_at > %s AND collected_at <= %s AND embedding_status = 'done'
            ORDER BY id
        """, (as_of - timedelta(days=7), as_of))
        article_ids = [row[0] for row in cur.fetchall()]

    counts = Counter()
    skill_patterns = load_skill_patterns() if article_ids else None
    for article_id in article_ids:
        try:
            result = recommend(article_id, as_of, top_n, skill_patterns=skill_patterns)
        except Exception:
            counts["failed"] += 1
            LOG.exception("Recommendation failed for article_id=%s", article_id)
            continue
        counts[result.status] += 1
        if result.status == "input_error":
            LOG.warning("article_id=%s input_error=%s", article_id, result.error_message)

    LOG.info(
        "as_of=%s targets=%d ok=%d empty=%d input_error=%d failed=%d elapsed_seconds=%.3f",
        as_of.isoformat(), len(article_ids), counts["ok"], counts["empty"],
        counts["input_error"], counts["failed"], time.monotonic() - started,
    )
    return counts


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--as-of", required=True, type=parse_as_of)
    parser.add_argument("--top-n", type=parse_top_n, default=DEFAULT_TOP_N)
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO)
    return 1 if refresh(args.as_of, args.top_n)["failed"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
