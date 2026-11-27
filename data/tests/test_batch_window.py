"""배치 처리 기간 계산"""

from datetime import date, datetime, timezone

import pytest

from common.batch_window import KST, default_run_date, format_utc, window_for


def test_window_is_kst_day_in_utc():
    window = window_for(date(2026, 11, 26))

    assert format_utc(window.start) == "2026-11-25T15:00:00Z"
    assert format_utc(window.end) == "2026-11-26T15:00:00Z"
    assert window.run_date == date(2026, 11, 26)


def test_default_run_date_is_previous_kst_day():
    run_at = datetime(2026, 11, 27, 1, 0, tzinfo=KST)

    assert default_run_date(run_at) == date(2026, 11, 26)


def test_default_run_date_uses_kst_even_when_utc_date_differs():
    # 2026-11-26T16:30Z = 2026-11-27 01:30 KST → 전날은 11/26
    run_at = datetime(2026, 11, 26, 16, 30, tzinfo=timezone.utc)

    assert default_run_date(run_at) == date(2026, 11, 26)


def test_default_run_date_rejects_naive_datetime():
    with pytest.raises(ValueError):
        default_run_date(datetime(2026, 11, 27, 1, 0))
