"""Kafka 공통 메시지 스키마 (담당: 유수정, 필드는 팀원과 합의).

Producer가 보내고 Flink Job이 읽는 기업 뉴스 JSON의 형태를 한 곳에서 정한다.
필드·형식을 바꿀 때는 docs/stream-contract.md와 함께 수정하고 팀원과 먼저 합의한다.

Producer 쪽
  to_message(article)      Article -> news.raw 메시지 dict
  dumps(message)           메시지 dict -> UTF-8 JSON bytes

Flink Job 쪽
  parse_message(raw)       bytes/str -> 검증된 메시지 dict
                           (JSON 실패: MessageParseError, 구조 오류: MessageSchemaError)
  from_message(message)    검증된 메시지 dict -> Article (storage 저장 로직 재사용용)
  dlq_message(...)         news.dlq로 보낼 오류 메시지 dict

정제(HTML 제거, URL 정규화)는 Producer 쪽 collector가 끝낸 상태로 보낸다.
Flink는 다시 정제하지 않고 검증만 한다.
"""

import hashlib
import json
import re
from datetime import datetime, timezone

from common.models import Article
from common.sources import NAVER_NEWS

SCHEMA_VERSION = 1
TIME_FORMAT = "%Y-%m-%dT%H:%M:%SZ"  # UTC, 초 단위, 끝에 Z

REQUIRED_FIELDS = (
    "schema_version",
    "article_id",
    "url",
    "source",
    "title",
    "published_at",
    "collected_at",
    "companies",
)
NULLABLE_FIELDS = ("summary", "publisher")

ERROR_PARSE = "parse"
ERROR_SCHEMA = "schema"

_ARTICLE_ID_RE = re.compile(r"^[0-9a-f]{64}$")
_TIME_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$")


class MessageError(ValueError):
    """메시지를 처리할 수 없을 때. error_type은 DLQ 메시지에 그대로 쓴다."""

    error_type = ERROR_SCHEMA


class MessageParseError(MessageError):
    """JSON으로 해석할 수 없음."""

    error_type = ERROR_PARSE


class MessageSchemaError(MessageError):
    """JSON이지만 필드·타입·형식이 계약과 다름."""

    error_type = ERROR_SCHEMA


# ── 공통 규칙 ──────────────────────────────────────────────


def make_article_id(url: str) -> str:
    """정규화 URL의 SHA-256 hex (64자). 메시지 key로도 쓴다."""
    return hashlib.sha256(url.encode("utf-8")).hexdigest()


def format_time(value: datetime) -> str:
    """timezone-aware datetime -> "2026-11-13T01:26:48Z" (UTC, 초 단위)."""
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError(f"datetime must be timezone-aware: {value!r}")
    return value.astimezone(timezone.utc).strftime(TIME_FORMAT)


def parse_time(value: str) -> datetime:
    """"2026-11-13T01:26:48Z" -> UTC datetime. 형식이 다르면 ValueError."""
    if not isinstance(value, str) or not _TIME_RE.match(value):
        raise ValueError(f"time must look like 2026-11-13T01:26:48Z: {value!r}")
    return datetime.strptime(value, TIME_FORMAT).replace(tzinfo=timezone.utc)


def is_valid_source(source: str) -> bool:
    return source == NAVER_NEWS or source.startswith("rss_")


# ── Producer 쪽 ────────────────────────────────────────────


def to_message(article: Article) -> dict:
    """Article을 news.raw 메시지 dict로 바꾼다. 결과는 validate_message를 통과한다."""
    message = {
        "schema_version": SCHEMA_VERSION,
        "article_id": make_article_id(article.url),
        "url": article.url,
        "source": article.source,
        "title": article.title,
        "summary": article.summary,
        "publisher": article.publisher,
        "published_at": format_time(article.published_at),
        "collected_at": format_time(article.collected_at),
        "companies": list(article.companies),
    }
    validate_message(message)
    return message


def dumps(message: dict) -> bytes:
    """메시지 dict -> Kafka value (UTF-8 JSON, 한글 그대로)."""
    return json.dumps(message, ensure_ascii=False, separators=(",", ":")).encode("utf-8")


# ── Flink 쪽 ───────────────────────────────────────────────


def parse_message(raw: bytes | str) -> dict:
    """Kafka value를 읽어 검증된 메시지 dict를 반환한다.

    JSON이 아니면 MessageParseError, 계약과 다르면 MessageSchemaError.
    """
    try:
        text = raw.decode("utf-8") if isinstance(raw, bytes) else raw
        message = json.loads(text)
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise MessageParseError(str(exc)) from exc
    validate_message(message)
    return message


def validate_message(message: object) -> None:
    """계약과 다르면 문제를 모두 모아 MessageSchemaError로 알린다.

    계약에 없는 추가 필드는 무시한다 (이후 버전에서 필드를 늘려도 기존 Job이 멈추지 않게).
    """
    if not isinstance(message, dict):
        raise MessageSchemaError(f"message must be a JSON object, got {type(message).__name__}")

    problems: list[str] = []
    missing = [name for name in REQUIRED_FIELDS if name not in message]
    if missing:
        problems.append(f"missing fields: {', '.join(missing)}")

    def check(name: str, ok: bool, rule: str) -> None:
        if name in message and not ok:
            problems.append(f"{name}: {rule} (got {message[name]!r})")

    version = message.get("schema_version")
    check("schema_version", type(version) is int and version == SCHEMA_VERSION, f"must be {SCHEMA_VERSION}")

    url = message.get("url")
    url_ok = isinstance(url, str) and url.startswith(("http://", "https://"))
    check("url", url_ok, "must be an http(s) URL")

    article_id = message.get("article_id")
    id_ok = isinstance(article_id, str) and bool(_ARTICLE_ID_RE.match(article_id))
    check("article_id", id_ok, "must be 64-char lowercase SHA-256 hex")
    if id_ok and url_ok and article_id != make_article_id(url):
        problems.append("article_id: does not match sha256(url)")

    source = message.get("source")
    check("source", isinstance(source, str) and is_valid_source(source), "must be naver_news or rss_*")

    title = message.get("title")
    check("title", isinstance(title, str) and title.strip() != "", "must be a non-empty string")

    for name in NULLABLE_FIELDS:
        value = message.get(name)
        check(name, value is None or isinstance(value, str), "must be a string or null")

    for name in ("published_at", "collected_at"):
        value = message.get(name)
        check(name, isinstance(value, str) and bool(_TIME_RE.match(value)), "must look like 2026-11-13T01:26:48Z")

    companies = message.get("companies")
    companies_ok = isinstance(companies, list) and all(isinstance(c, str) for c in companies)
    check("companies", companies_ok, "must be a list of strings")

    if problems:
        raise MessageSchemaError("; ".join(problems))


def from_message(message: dict) -> Article:
    """검증된 메시지 dict -> Article. storage.repository 저장 로직을 그대로 쓰기 위해."""
    return Article(
        url=message["url"],
        source=message["source"],
        title=message["title"],
        summary=message.get("summary"),
        publisher=message.get("publisher"),
        published_at=parse_time(message["published_at"]),
        collected_at=parse_time(message["collected_at"]),
        companies=list(message["companies"]),
    )


def dlq_message(
    raw: bytes | str | None,
    error: MessageError | Exception,
    source_topic: str,
    partition: int | None = None,
    offset: int | None = None,
    failed_at: datetime | None = None,
) -> dict:
    """news.dlq로 보낼 오류 메시지 dict. raw는 원본을 그대로 문자열로 남긴다."""
    if isinstance(raw, bytes):
        raw = raw.decode("utf-8", errors="replace")
    return {
        "error_type": getattr(error, "error_type", ERROR_SCHEMA),
        "error": str(error),
        "raw": raw,
        "source_topic": source_topic,
        "partition": partition,
        "offset": offset,
        "failed_at": format_time(failed_at or datetime.now(timezone.utc)),
    }
