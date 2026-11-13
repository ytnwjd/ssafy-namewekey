import json
from datetime import datetime, timezone

from common import message
from common.models import Article
from consumer.job import route_message


def _article_json() -> str:
    now = datetime.now(timezone.utc)
    article = Article(
        url="https://example.com/b02-valid",
        source="naver_news",
        title="정상 기사",
        summary=None,
        publisher=None,
        published_at=now,
        collected_at=now,
        companies=[],
    )
    return message.dumps(message.to_message(article)).decode("utf-8")


def test_broken_json_is_routed_to_parse_dlq_with_original_value():
    raw = '{"title":"broken'

    route, value = route_message(raw, "news.raw")

    assert route == "dlq"
    dlq = json.loads(value)
    assert dlq["error_type"] == "parse"
    assert dlq["raw"] == raw
    assert dlq["source_topic"] == "news.raw"
    assert dlq["error"]


def test_invalid_contract_json_is_routed_to_schema_dlq():
    raw = json.dumps({"schema_version": 1, "title": "missing contract fields"})

    route, value = route_message(raw, "news.raw")

    assert route == "dlq"
    dlq = json.loads(value)
    assert dlq["error_type"] == "schema"
    assert dlq["raw"] == raw
    assert "missing fields" in dlq["error"]


def test_valid_article_with_nullable_fields_stays_in_normal_stream():
    raw = _article_json()

    route, value = route_message(raw, "news.raw")

    assert route == "valid"
    assert value == raw
    parsed = message.parse_message(value)
    assert parsed["summary"] is None
    assert parsed["publisher"] is None
