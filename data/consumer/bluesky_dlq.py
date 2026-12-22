"""Bluesky 처리 오류의 DLQ 메시지를 생성한다."""

from datetime import datetime, timezone
from uuid import uuid4

from common.bluesky_message import URI_RE


ERRORS = {
    "invalid_utf8": ("deserialize", "Invalid UTF-8"),
    "invalid_json": ("deserialize", "Invalid JSON"),
    "schema_validation_failed": ("validate", "Invalid Bluesky schema"),
    "invalid_message_key": ("validate", "Invalid Kafka key"),
    "key_payload_mismatch": ("validate", "Key and URI mismatch"),
}


def safe_key(key):
    if isinstance(key, bytes):
        try:
            key = key.decode("utf-8")
        except UnicodeDecodeError:
            return None

    if (
        isinstance(key, str)
        and len(key) <= 4096
        and URI_RE.fullmatch(key)
    ):
        return key

    return None


def build_dlq(partition, offset, key, error_code):
    if type(partition) is not int or partition < 0:
        raise ValueError("Invalid Kafka partition")

    if type(offset) is not int or offset < 0:
        raise ValueError("Invalid Kafka offset")

    if error_code not in ERRORS:
        raise ValueError("Unsupported DLQ error code")

    stage, message = ERRORS[error_code]
    timestamp = datetime.now(timezone.utc).isoformat(
        timespec="milliseconds"
    ).replace("+00:00", "Z")

    original_key = safe_key(key)

    record = {
        "dlq_id": str(uuid4()),
        "schema_version": 1,
        "failed_at": timestamp,
        "source": "flink-bluesky-trends",
        "original": {
            "topic": "bluesky.raw",
            "partition": partition,
            "offset": offset,
            "key": original_key,
            "event_id": None,
            "event_type": None,
            "schema_version": None,
        },
        "error": {
            "error_type": "permanent",
            "error_code": error_code,
            "error_message": message,
            "stage": stage,
            "retry_count": 0,
            "first_failed_at": timestamp,
            "last_failed_at": timestamp,
        },
        "recovery": {
            "payload_policy": "metadata_only",
            "is_masked": True,
            "is_replayable": False,
            "replay_count": 0,
        },
        "original_message": None,
    }

    kafka_key = original_key or f"bluesky.raw:{partition}:{offset}"
    return kafka_key.encode("utf-8"), record
