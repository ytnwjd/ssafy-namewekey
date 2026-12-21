"""Bluesky 집계 문서의 Elasticsearch 저장."""

import json
from urllib.error import HTTPError
from urllib.parse import quote, urlencode
from urllib.request import Request, urlopen

from consumer.bluesky_es_document import build_document


def build_request(
    endpoint, skill_id, window_size, window_start_ms, mention_count
):
    index, doc_id, document = build_document(
        skill_id, window_size, window_start_ms, mention_count
    )

    version = mention_count + 1
    if version > 2**63 - 1:
        raise ValueError("version exceeds Elasticsearch long range")

    query = urlencode({
        "version": version,
        "version_type": "external_gte",
    })
    url = (
        f"{endpoint.rstrip('/')}/{quote(index, safe='')}"
        f"/_doc/{quote(doc_id, safe='')}?{query}"
    )

    return Request(
        url,
        data=json.dumps(document, ensure_ascii=False).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="PUT",
    )


def persist_count(endpoint, skill_id, window_size, window_start_ms,
                  mention_count, *, opener=urlopen):
    request = build_request(
        endpoint, skill_id, window_size, window_start_ms, mention_count
    )

    try:
        with opener(request, timeout=10) as response:
            response.read()
        return "written"
    except HTTPError as exc:
        if exc.code == 409:
            try:
                body = json.loads(exc.read())
                error = body.get("error", {})
                if (
                    isinstance(error, dict)
                    and error.get("type") == "version_conflict_engine_exception"
                ):
                    return "stale"
            except (ValueError, AttributeError):
                pass
        raise
