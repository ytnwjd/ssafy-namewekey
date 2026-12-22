"""Bluesky 게시글 Kafka 메시지 생성 및 검증."""

import json
import re
from datetime import datetime, timedelta, timezone
from uuid import UUID, uuid4


EVENT_TYPE = "bluesky.post.collected"
SOURCE = "bluesky-collector"
SCHEMA_VERSION = 1
MAX_VALUE_BYTES = 64 * 1024

URI_RE = re.compile(
    r"at://did:[a-z0-9]+:[A-Za-z0-9._:%-]+/"
    r"app\.bsky\.feed\.post/[A-Za-z0-9._~:-]+"
)
TIME_RE = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\.\d{3}Z")
REQUIRED = {"uri", "cid", "text", "created_at"}
OPTIONAL = {
    "langs", "tags", "search_keywords",
    "reply_parent_uri", "quoted_post_uri",
}


class BlueskyMessageError(ValueError):
    """Bluesky 메시지 계약 위반."""


def utc_milliseconds(value: str) -> str:
    """시간대가 있는 시각을 UTC 밀리초 형식으로 변환한다."""
    try:
        parsed = datetime.fromisoformat(
            value[:-1] + "+00:00" if value.endswith("Z") else value
        )
        if parsed.utcoffset() is None:
            raise ValueError("timezone required")
        return parsed.astimezone(timezone.utc).isoformat(
            timespec="milliseconds"
        ).replace("+00:00", "Z")
    except (ValueError, TypeError, AttributeError) as exc:
        raise BlueskyMessageError("invalid timestamp") from exc


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(
        timespec="milliseconds"
    ).replace("+00:00", "Z")


def _validate_uri(value: object) -> None:
    if (
        not isinstance(value, str)
        or len(value) > 2048
        or not URI_RE.fullmatch(value)
    ):
        raise BlueskyMessageError("invalid DID post URI")


def _validate_time(value: object) -> None:
    if not isinstance(value, str) or not TIME_RE.fullmatch(value):
        raise BlueskyMessageError("timestamp must be UTC milliseconds")
    utc_milliseconds(value)


def validate_message(message: dict) -> None:
    """Producer가 발행할 메시지의 내부 계약을 검사한다."""
    envelope = {
        "event_id", "event_type", "schema_version", "source",
        "occurred_at", "produced_at", "payload",
    }
    if not isinstance(message, dict) or set(message) != envelope:
        raise BlueskyMessageError("invalid envelope fields")

    try:
        event_id = UUID(message["event_id"])
    except (ValueError, TypeError, AttributeError) as exc:
        raise BlueskyMessageError("invalid event_id") from exc

    if event_id.version != 4:
        raise BlueskyMessageError("event_id must be UUID v4")

    if (
        message["event_type"] != EVENT_TYPE
        or message["source"] != SOURCE
        or type(message["schema_version"]) is not int
        or message["schema_version"] != SCHEMA_VERSION
    ):
        raise BlueskyMessageError("invalid event metadata")

    _validate_time(message["occurred_at"])
    _validate_time(message["produced_at"])

    payload = message["payload"]
    if not isinstance(payload, dict):
        raise BlueskyMessageError("payload must be an object")

    if not REQUIRED <= set(payload) or set(payload) - REQUIRED - OPTIONAL:
        raise BlueskyMessageError("invalid payload fields")

    _validate_uri(payload["uri"])
    _validate_time(payload["created_at"])

    cid = payload["cid"]
    if not isinstance(cid, str) or not re.fullmatch(r"[A-Za-z0-9]{1,256}", cid):
        raise BlueskyMessageError("invalid cid")

    text = payload["text"]
    if not isinstance(text, str) or not text.strip() or len(text) > 3000:
        raise BlueskyMessageError("invalid text")

    for field, limit, max_length in (
        ("langs", 10, 63),
        ("tags", 50, 200),
        ("search_keywords", 50, 200),
    ):
        values = payload.get(field, [])
        if not isinstance(values, list) or len(values) > limit:
            raise BlueskyMessageError(f"invalid {field}")
        if any(
            not isinstance(v, str) or not v.strip() or len(v) > max_length
            for v in values
        ):
            raise BlueskyMessageError(f"invalid {field} item")
        if len(set(values)) != len(values):
            raise BlueskyMessageError(f"duplicate {field}")
        if field == "langs" and any(len(v) < 2 for v in values):
            raise BlueskyMessageError("invalid language length")
        if field == "tags" and any(
            "#" in v or any(c.isspace() for c in v) for v in values
        ):
            raise BlueskyMessageError("invalid tag")

    for field in ("reply_parent_uri", "quoted_post_uri"):
        if payload.get(field) is not None:
            _validate_uri(payload[field])


def jetstream_timestamp(time_us: int) -> str:
    """Convert the Jetstream cursor timestamp to UTC milliseconds."""
    if type(time_us) is not int or time_us <= 0:
        raise BlueskyMessageError("invalid Jetstream time_us")

    try:
        timestamp = (
            datetime(1970, 1, 1, tzinfo=timezone.utc)
            + timedelta(microseconds=time_us)
        )
    except (OverflowError, ValueError) as exc:
        raise BlueskyMessageError(
            "invalid Jetstream timestamp"
        ) from exc

    if timestamp > datetime.now(timezone.utc) + timedelta(seconds=60):
        raise BlueskyMessageError(
            "Jetstream timestamp exceeds future tolerance"
        )

    return timestamp.isoformat(
        timespec="milliseconds"
    ).replace("+00:00", "Z")


def to_message(
    payload: dict,
    *,
    occurred_at: str | None = None,
) -> dict:
    """정규화된 게시글을 최초 발행 Envelope로 감싼다."""
    if not isinstance(payload, dict):
        raise BlueskyMessageError("payload must be an object")

    normalized = dict(payload)
    if "created_at" in normalized:
        normalized["created_at"] = utc_milliseconds(normalized["created_at"])

    message = {
        "event_id": str(uuid4()),
        "event_type": EVENT_TYPE,
        "schema_version": SCHEMA_VERSION,
        "source": SOURCE,
        "occurred_at": (
            utc_milliseconds(occurred_at)
            if occurred_at is not None
            else _now()
        ),
        "produced_at": _now(),
        "payload": normalized,
    }
    validate_message(message)
    return message


def serialize(message: dict) -> tuple[bytes, bytes]:
    """Kafka record key와 JSON value를 반환한다."""
    validate_message(message)
    value = json.dumps(
        message, ensure_ascii=False, allow_nan=False, separators=(",", ":")
    ).encode("utf-8")

    if len(value) > MAX_VALUE_BYTES:
        raise BlueskyMessageError("message exceeds 64 KiB")

    return message["payload"]["uri"].encode("utf-8"), value
