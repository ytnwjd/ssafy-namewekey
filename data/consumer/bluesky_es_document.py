"""Bluesky 기술 집계 결과를 Elasticsearch 문서로 변환한다."""

import hashlib
import json
from datetime import datetime, timedelta, timezone

EPOCH = datetime(1970, 1, 1, tzinfo=timezone.utc)

WINDOW_MS = {
    "1m": 60_000,
    "1h": 3_600_000,
    "24h": 86_400_000,
}


def build_document(
    skill_id: str,
    window_size: str,
    window_start_ms: int,
    mention_count: int,
) -> tuple[str, str, dict]:
    """인덱스명, 문서 ID, 문서 본문을 생성한다."""
    if not isinstance(skill_id, str) or not skill_id.strip():
        raise ValueError("skill_id must be a non-empty string")

    if window_size not in WINDOW_MS:
        raise ValueError("unsupported window size")

    if type(window_start_ms) is not int:
        raise ValueError("window_start_ms must be an integer")

    if window_start_ms % WINDOW_MS[window_size] != 0:
        raise ValueError("window start must be aligned")

    if type(mention_count) is not int or mention_count < 0:
        raise ValueError("mention_count must be a non-negative integer")

    start = EPOCH + timedelta(milliseconds=window_start_ms)
    end = start + timedelta(milliseconds=WINDOW_MS[window_size])

    identity = json.dumps(
        [skill_id, window_size, window_start_ms],
        ensure_ascii=False,
        separators=(",", ":"),
    ).encode("utf-8")

    document_id = hashlib.sha256(identity).hexdigest()
    index = f"tech-mentions-{start:%Y.%m.%d}"

    def format_time(value: datetime) -> str:
        return value.isoformat(timespec="milliseconds").replace("+00:00", "Z")

    document = {
        "skill_id": skill_id,
        "window_size": window_size,
        "window_start": format_time(start),
        "window_end": format_time(end),
        "mention_count": mention_count,
    }

    return index, document_id, document
