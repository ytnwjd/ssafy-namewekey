"""Bluesky 게시글의 기술별 시간 윈도우 기여 데이터 생성."""

from datetime import datetime, timedelta, timezone
from typing import Callable, Iterable

from common.bluesky_message import validate_message


EPOCH = datetime(1970, 1, 1, tzinfo=timezone.utc)

WINDOWS = (
    ("1m", 60_000),
    ("1h", 3_600_000),
    ("24h", 86_400_000),
)


def event_time_ms(created_at: str) -> int:
    """UTC 작성 시각을 Unix 밀리초로 변환한다."""
    parsed = datetime.fromisoformat(
        created_at.replace("Z", "+00:00")
    )

    if parsed.utcoffset() is None:
        raise ValueError("timezone required")

    return (parsed.astimezone(timezone.utc) - EPOCH) // timedelta(
        milliseconds=1
    )


def window_start(timestamp_ms: int, size_ms: int) -> int:
    """UTC 고정 윈도우 시작 시각을 계산한다."""
    if size_ms <= 0:
        raise ValueError("window size must be positive")

    return timestamp_ms // size_ms * size_ms


def post_contributions(
    message: dict,
    extract_skill_ids: Callable[[str], Iterable[str]],
) -> list[dict]:
    """검증된 게시글을 기술별 윈도우 기여 데이터로 변환한다."""
    validate_message(message)

    payload = message["payload"]
    timestamp_ms = event_time_ms(message["occurred_at"])

    # 게시글 본문에서 추출된 기술만 사용한다.
    skill_ids = sorted(set(extract_skill_ids(payload["text"])))

    contributions = []

    for skill_id in skill_ids:
        for window_size, size_ms in WINDOWS:
            contributions.append({
                "skill_id": skill_id,
                "window_size": window_size,
                "window_start_ms": window_start(
                    timestamp_ms, size_ms
                ),
                "count": 1,
            })

    return contributions
