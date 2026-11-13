"""common/message.py 테스트 (담당: 유수정)."""

import json
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import pytest

from common.message import (
    ERROR_PARSE,
    ERROR_SCHEMA,
    MessageParseError,
    MessageSchemaError,
    dlq_message,
    dumps,
    format_time,
    from_message,
    make_article_id,
    parse_message,
    parse_time,
    to_message,
    validate_message,
)
from common.models import Article

KST = ZoneInfo("Asia/Seoul")
URL = "https://www.etnews.com/20261113000084"


def _article(**overrides) -> Article:
    fields = dict(
        url=URL,
        source="rss_etnews",
        title="삼성전자, AI 반도체 투자 확대",
        summary="삼성전자가 투자를 늘린다.",
        publisher="전자신문",
        published_at=datetime(2026, 11, 13, 10, 26, 48, 123456, tzinfo=KST),
        collected_at=datetime(2026, 11, 13, 2, 0, 3, tzinfo=timezone.utc),
        companies=["삼성전자"],
    )
    fields.update(overrides)
    return Article(**fields)


@pytest.fixture
def message() -> dict:
    return to_message(_article())


# ── 공통 규칙 ──────────────────────────────────────────────


def test_article_id_is_sha256_of_url():
    article_id = make_article_id(URL)
    assert len(article_id) == 64
    assert article_id == make_article_id(URL)
    assert article_id != make_article_id(URL + "/other")


def test_format_time_converts_to_utc_seconds_with_z():
    kst = datetime(2026, 11, 13, 10, 26, 48, 999999, tzinfo=KST)
    assert format_time(kst) == "2026-11-13T01:26:48Z"


def test_format_time_rejects_naive_datetime():
    with pytest.raises(ValueError):
        format_time(datetime(2026, 11, 13, 1, 26, 48))


def test_parse_time_round_trip():
    assert parse_time("2026-11-13T01:26:48Z") == datetime(2026, 11, 13, 1, 26, 48, tzinfo=timezone.utc)


@pytest.mark.parametrize(
    "value",
    ["2026-11-13T01:26:48+00:00", "2026-11-13 01:26:48Z", "2026-11-13T01:26:48.123Z", "Fri, 13 Nov 2026", 0],
)
def test_parse_time_rejects_other_formats(value):
    with pytest.raises(ValueError):
        parse_time(value)


# ── Producer 쪽 ────────────────────────────────────────────


def test_to_message_matches_contract(message):
    assert message == {
        "schema_version": 1,
        "article_id": make_article_id(URL),
        "url": URL,
        "source": "rss_etnews",
        "title": "삼성전자, AI 반도체 투자 확대",
        "summary": "삼성전자가 투자를 늘린다.",
        "publisher": "전자신문",
        "published_at": "2026-11-13T01:26:48Z",
        "collected_at": "2026-11-13T02:00:03Z",
        "companies": ["삼성전자"],
    }


def test_to_message_keeps_nulls_and_empty_companies():
    message = to_message(_article(summary=None, publisher=None, companies=[]))
    assert message["summary"] is None
    assert message["publisher"] is None
    assert message["companies"] == []


def test_to_message_rejects_article_breaking_contract():
    with pytest.raises(MessageSchemaError):
        to_message(_article(title=""))


def test_dumps_is_utf8_json_without_escaping_korean(message):
    raw = dumps(message)
    assert isinstance(raw, bytes)
    assert "삼성전자".encode("utf-8") in raw
    assert json.loads(raw) == message


# ── Flink 쪽 ───────────────────────────────────────────────


def test_parse_message_round_trip(message):
    assert parse_message(dumps(message)) == message
    assert parse_message(dumps(message).decode("utf-8")) == message


@pytest.mark.parametrize("raw", [b"{not json", b"", "\ud800".encode("utf-8", "surrogatepass")])
def test_broken_json_is_parse_error(raw):
    with pytest.raises(MessageParseError) as exc_info:
        parse_message(raw)
    assert exc_info.value.error_type == ERROR_PARSE


@pytest.mark.parametrize("raw", [b"[]", b"123", b'"text"', b"null"])
def test_non_object_json_is_schema_error(raw):
    with pytest.raises(MessageSchemaError) as exc_info:
        parse_message(raw)
    assert exc_info.value.error_type == ERROR_SCHEMA


@pytest.mark.parametrize(
    ("field", "value", "expected_text"),
    [
        ("schema_version", 2, "schema_version"),
        ("schema_version", True, "schema_version"),
        ("url", "ftp://example.com/a", "url"),
        ("article_id", "ABC", "article_id"),
        ("article_id", "0" * 64, "does not match"),
        ("source", "twitter", "source"),
        ("title", "   ", "title"),
        ("title", None, "title"),
        ("summary", 123, "summary"),
        ("publisher", ["전자신문"], "publisher"),
        ("published_at", "2026-11-13T10:26:48+09:00", "published_at"),
        ("collected_at", "2026-11-13", "collected_at"),
        ("companies", "삼성전자", "companies"),
        ("companies", ["삼성전자", 1], "companies"),
    ],
)
def test_invalid_field_is_schema_error(message, field, value, expected_text):
    message[field] = value
    with pytest.raises(MessageSchemaError) as exc_info:
        validate_message(message)
    assert expected_text in str(exc_info.value)


@pytest.mark.parametrize("field", ["article_id", "url", "title", "published_at", "companies"])
def test_missing_required_field_is_schema_error(message, field):
    del message[field]
    with pytest.raises(MessageSchemaError) as exc_info:
        validate_message(message)
    assert "missing fields" in str(exc_info.value)
    assert field in str(exc_info.value)


@pytest.mark.parametrize("field", ["summary", "publisher"])
def test_nullable_fields_may_be_null_or_absent(message, field):
    message[field] = None
    validate_message(message)
    del message[field]
    validate_message(message)


def test_summary_null_message_passes(message):
    """요약이 없는 피드(예: 한국경제) 기사도 통과한다. 임베딩 입력은 제목만 쓴다."""
    message["summary"] = None
    validate_message(message)


def test_unknown_extra_field_is_ignored(message):
    message["future_field"] = "added in a later version"
    validate_message(message)


def test_all_problems_are_reported_together(message):
    message["title"] = ""
    message["companies"] = "x"
    with pytest.raises(MessageSchemaError) as exc_info:
        validate_message(message)
    assert "title" in str(exc_info.value) and "companies" in str(exc_info.value)


def test_naver_source_is_valid(message):
    message["source"] = "naver_news"
    validate_message(message)


def test_from_message_restores_article(message):
    article = from_message(message)
    expected = _article(published_at=datetime(2026, 11, 13, 1, 26, 48, tzinfo=timezone.utc))
    assert article == expected
    assert article.published_at.tzinfo is not None


# ── DLQ ────────────────────────────────────────────────────


def test_dlq_message_for_parse_error():
    raw = b'{"title": "broken'
    with pytest.raises(MessageParseError) as exc_info:
        parse_message(raw)

    failed_at = datetime(2026, 11, 13, 2, 0, 5, tzinfo=timezone.utc)
    dlq = dlq_message(raw, exc_info.value, "news.raw", partition=0, offset=1532, failed_at=failed_at)

    assert dlq["error_type"] == "parse"
    assert dlq["raw"] == '{"title": "broken'
    assert dlq["source_topic"] == "news.raw"
    assert (dlq["partition"], dlq["offset"]) == (0, 1532)
    assert dlq["failed_at"] == "2026-11-13T02:00:05Z"
    json.dumps(dlq)  # DLQ 메시지 자체도 JSON으로 보낼 수 있어야 함


def test_dlq_message_for_schema_error_and_unexpected_error(message):
    message["title"] = ""
    with pytest.raises(MessageSchemaError) as exc_info:
        validate_message(message)
    assert dlq_message(dumps(message), exc_info.value, "news.raw")["error_type"] == "schema"

    other = dlq_message(None, RuntimeError("boom"), "news.raw")
    assert other["error_type"] == "schema"
    assert other["raw"] is None
    assert other["failed_at"].endswith("Z")


def test_dlq_keeps_undecodable_bytes():
    dlq = dlq_message(b"\xff\xfe", MessageParseError("bad utf-8"), "news.raw")
    assert isinstance(dlq["raw"], str)
    assert datetime.now(timezone.utc) - parse_time(dlq["failed_at"]) < timedelta(minutes=1)
