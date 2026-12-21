"""Elasticsearch 시간별 언급량을 급상승 순위에 연결한다."""

import json
from datetime import datetime, timedelta, timezone
from urllib.request import Request, urlopen

from consumer.bluesky_ranking import rank_rising

HOUR = timedelta(hours=1)


def hour_bounds(now):
    if now.tzinfo is None or now.utcoffset() is None:
        raise ValueError("timezone required")

    end = now.astimezone(timezone.utc).replace(
        minute=0, second=0, microsecond=0
    )
    return end - HOUR, end


def fetch_counts(endpoint, start, end, window_size="1h"):
    counts = {}
    after = None

    while True:
        composite = {
            "size": 500,
            "sources": [
                {"skill": {"terms": {"field": "skill_id.keyword"}}}
            ],
        }
        if after is not None:
            composite["after"] = after

        body = {
            "size": 0,
            "query": {
                "bool": {
                    "filter": [
                        {"term": {"window_size.keyword": window_size}},
                        {"range": {"window_start": {"gte": start.isoformat(), "lt": end.isoformat()}}},
                    ]
                }
            },
            "aggs": {
                "skills": {
                    "composite": composite,
                    "aggs": {
                        "mentions": {
                            "sum": {"field": "mention_count"}
                        }
                    },
                }
            },
        }

        request = Request(
            endpoint.rstrip("/") + "/tech-mentions-*/_search",
            data=json.dumps(body).encode(),
            headers={"Content-Type": "application/json"},
            method="POST",
        )

        with urlopen(request, timeout=10) as response:
            result = json.load(response)

        if result.get("timed_out") or result.get("_shards", {}).get("failed", 0):
            raise RuntimeError("Incomplete Elasticsearch response")

        aggregation = result["aggregations"]["skills"]
        buckets = aggregation["buckets"]

        for bucket in buckets:
            counts[bucket["key"]["skill"]] = int(
                bucket["mentions"]["value"]
            )

        next_after = aggregation.get("after_key")
        if not buckets or not next_after:
            break
        if next_after == after:
            raise RuntimeError("Repeated Elasticsearch page")
        after = next_after

    return counts


def rising_trends(endpoint, now=None, limit=10):
    now = now or datetime.now(timezone.utc)
    start, end = hour_bounds(now)

    current = fetch_counts(endpoint, start, end)
    previous = fetch_counts(endpoint, start - HOUR, start)

    return rank_rising(current, previous, limit)



def live_rising_trends(endpoint, now=None, limit=10, lag_minutes=5):
    if type(lag_minutes) is not int or lag_minutes < 0:
        raise ValueError("invalid lag_minutes")

    now = now or datetime.now(timezone.utc)
    if now.tzinfo is None or now.utcoffset() is None:
        raise ValueError("timezone required")

    end = now.astimezone(timezone.utc).replace(
        second=0, microsecond=0
    ) - timedelta(minutes=lag_minutes)

    start = end - HOUR

    current = fetch_counts(endpoint, start, end, "1m")
    previous = fetch_counts(endpoint, start - HOUR, start, "1m")

    return rank_rising(current, previous, limit)
