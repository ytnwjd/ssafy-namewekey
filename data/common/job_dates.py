"""채용 공고 날짜를 정규화하고 명시된 기준일의 상태를 계산한다."""

import re

from datetime import date, datetime, timezone


class JobDateError(ValueError):
    """날짜 정규화 또는 날짜 간 일관성 검증 실패."""


def parse_date(value):
    """빈 값은 None, 지원하는 날짜 표기는 date로 반환한다."""
    if not isinstance(value, str):
        raise JobDateError("DATE_MUST_BE_STRING")

    value = value.strip()

    if not value or value.casefold() in {"null", "none", "nan", "n/a"}:
        return None

    if not re.fullmatch(r"\d{4}([-/])\d{2}\1\d{2}", value):
        raise JobDateError("INVALID_DATE_FORMAT")

    try:
        return date.fromisoformat(value.replace("/", "-"))
    except ValueError as error:
        raise JobDateError("INVALID_CALENDAR_DATE") from error


def parse_boolean(value):
    """명시된 true/false만 대소문자 구분 없이 허용한다."""
    if not isinstance(value, str):
        raise JobDateError("BOOLEAN_MUST_BE_STRING")

    normalized = value.strip().casefold()

    if normalized not in {"true", "false"}:
        raise JobDateError("INVALID_ALWAYS_OPEN_VALUE")

    return normalized == "true"


def normalize_timestamp(value, *, allow_unknown_timezone=False):
    """시간대가 명시된 수집 시각을 UTC 문자열로 반환한다."""
    if not isinstance(value, str):
        raise JobDateError("TIMESTAMP_MUST_BE_STRING")

    value = value.strip()

    if value.endswith("Z"):
        value = value[:-1] + "+00:00"

    try:
        timestamp = datetime.fromisoformat(value)
    except ValueError as error:
        raise JobDateError("INVALID_COLLECTION_TIMESTAMP") from error

    if timestamp.tzinfo is None or timestamp.utcoffset() is None:
        if allow_unknown_timezone:
            return None
        raise JobDateError("COLLECTION_TIMEZONE_REQUIRED")

    return (
        timestamp.astimezone(timezone.utc)
        .isoformat()
        .replace("+00:00", "Z")
    )


def normalize_job_dates(
    payload,
    *,
    reference_date,
    allow_unknown_collection_timezone=False,
):
    """Rawから日付を計算する。評価用正解データには依存しない。"""
    if type(reference_date) is not date:
        raise JobDateError("REFERENCE_DATE_REQUIRED")

    posted = parse_date(payload["posting_start_date"])
    deadline = parse_date(payload["posting_end_date"])
    always_open = parse_boolean(payload["is_always_open"])
    collected = normalize_timestamp(
        payload["collected_at"],
        allow_unknown_timezone=allow_unknown_collection_timezone,
    )

    if always_open and deadline is not None:
        raise JobDateError("ALWAYS_OPEN_WITH_DEADLINE")

    if posted is not None and deadline is not None and posted > deadline:
        raise JobDateError("POSTED_AFTER_DEADLINE")

    if posted is not None and posted > reference_date:
        status = "scheduled"
        active = False
        visible = False
    elif always_open:
        status = "always_open"
        active = True
        visible = True
    elif deadline is None:
        status = "unknown_deadline"
        active = False
        visible = True
    else:
        remaining_days = (deadline - reference_date).days

        if remaining_days < 0:
            status = "expired"
            active = False
        else:
            status = {
                0: "due_today",
                2: "due_d2",
                3: "due_d3",
            }.get(remaining_days, "active_regular")
            active = True

        visible = True

    return {
        "posted_at": posted.isoformat() if posted else None,
        "deadline_at": deadline.isoformat() if deadline else None,
        "collected_at": collected,
        "collection_timezone_status": (
            "unknown"
            if collected is None
            else "explicit"
        ),
        "is_always_open": always_open,
        "date_status": status,
        "is_active": active,
        "general_listing_allowed": visible,
        "reference_date": reference_date.isoformat(),
    }
