"""배치 처리 기간 계산.

하루 = KST 00:00 ~ 다음 날 00:00, 시작 포함 · 끝 제외.
DB는 UTC로 저장하므로 KST 하루를 UTC 범위로 바꿔 조회한다.
Airflow DAG, Spark Job, 리포트가 같은 함수를 써서 기간이 어긋나지 않게 한다.
"""

from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

KST = ZoneInfo("Asia/Seoul")


@dataclass(frozen=True)
class BatchWindow:
    """KST 하루 하나의 처리 기간. 조회 조건은 start <= collected_at < end."""

    run_date: date  # 집계 대상 날짜(KST) = news_stat_daily.stat_date
    start: datetime  # UTC, 포함
    end: datetime  # UTC, 제외


def window_for(run_date: date) -> BatchWindow:
    """run_date(KST 날짜)의 처리 기간을 UTC로 돌려준다."""
    start_kst = datetime.combine(run_date, time.min, tzinfo=KST)
    end_kst = start_kst + timedelta(days=1)
    return BatchWindow(
        run_date=run_date,
        start=start_kst.astimezone(timezone.utc),
        end=end_kst.astimezone(timezone.utc),
    )


def default_run_date(now: datetime | None = None) -> date:
    """실행 시각 기준 전날(KST).

    예: 2026-11-27 01:00 KST 실행 → 2026-11-26.
    Airflow에서는 data_interval_end를 now로 넘긴다 (data_interval을 그대로 쓰지 않는다).
    """
    current = now or datetime.now(timezone.utc)
    if current.tzinfo is None:
        raise ValueError("now must be timezone-aware")
    return current.astimezone(KST).date() - timedelta(days=1)


def format_utc(dt: datetime) -> str:
    """스트리밍 계약과 같은 형식: 2026-11-25T15:00:00Z"""
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
