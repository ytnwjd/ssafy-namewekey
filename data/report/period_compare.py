"""기간별 비교 (8회차 F806). news_stat_daily만 읽는다 (원본 기사를 다시 조회하지 않음).

비교 기준 (batch-contract.md "기간 비교"):
  - 전날 대비: D 하루 vs D-1 하루
  - 전주 대비: 최근 7일(D-6 ~ D) vs 그 전 7일(D-13 ~ D-7)의 **하루 평균**
    합계 행이 없는 날(배치 미실행)은 0으로 치지 않고 평균에서 뺀다. 빈 입력인 날(합계 0)은 0으로 센다.
  - 비교 대상이 0이면 증감률 대신 "신규", 비교 대상 기간에 데이터가 없으면 "비교 불가"
  - 키워드는 날마다 상위 10개만 저장되므로 건수가 아니라 순위 변화(새로 진입 · 빠짐)만 본다
"""

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, timedelta

DAYS_PER_PERIOD = 7
TREND_DAYS = 14
MOVER_N = 5

HISTORY_SQL = """
    SELECT s.stat_date, s.company_id, c.name, s.article_count, s.category_counts, s.top_keywords
    FROM news_stat_daily s
    LEFT JOIN company c ON c.id = s.company_id
    WHERE s.stat_date BETWEEN %s AND %s
"""


@dataclass(frozen=True)
class DayStat:
    """하루치 통계 (합계 행이 있는 날만 만든다)."""

    stat_date: date
    article_count: int
    category_counts: dict[str, int]
    company_counts: dict[str, int]
    keywords: list[str]  # 순위 순서


@dataclass(frozen=True)
class Period:
    """연속된 날짜 구간의 합 · 하루 평균. 데이터 없는 날은 days에서 빠진다."""

    start: date
    end: date  # 포함
    days: int  # 합계 행이 있는 날 수
    missing: list[date]
    article_count: int
    category_counts: dict[str, int]
    company_counts: dict[str, int]

    def average(self, value: int) -> float | None:
        """하루 평균. 데이터 있는 날이 없으면 None."""
        return value / self.days if self.days else None


@dataclass(frozen=True)
class Change:
    """한 지표의 현재 · 비교 대상 값과 증감. previous가 None이면 비교 불가."""

    label: str
    current: float
    previous: float | None

    @property
    def delta(self) -> float | None:
        """현재 - 비교 대상. 비교 대상이 없으면 None."""
        return None if self.previous is None else self.current - self.previous

    @property
    def rate_text(self) -> str:
        """증감률 표시 문자열: +12.5% / 신규 / - / 비교 불가."""
        if self.previous is None:
            return "비교 불가"
        if self.previous == 0:
            return "신규" if self.current > 0 else "-"
        return f"{(self.current - self.previous) / self.previous * 100:+.1f}%"


@dataclass(frozen=True)
class KeywordShift:
    """오늘 상위 키워드와 전날 상위 키워드의 차이."""

    entered: list[str]  # 오늘 새로 순위에 들어온 키워드
    dropped: list[str]  # 전날 순위에서 빠진 키워드
    rank_changes: list[tuple[str, int, int]]  # (키워드, 전날 순위, 오늘 순위), 둘 다 있는 것


@dataclass(frozen=True)
class Comparison:
    """리포트 "기간 비교" 섹션과 AI 해설에 쓰는 값 묶음."""

    run_date: date
    today: DayStat | None
    yesterday: DayStat | None
    recent: Period  # D-6 ~ D
    prior: Period  # D-13 ~ D-7
    trend: list[tuple[date, int | None]]  # 최근 TREND_DAYS일 기사 수, 데이터 없으면 None
    day_changes: list[Change]  # 전체 + 카테고리, 전날 대비
    week_changes: list[Change]  # 전체 + 카테고리, 하루 평균 기준
    company_movers: list[Change]  # 하루 평균 증감 절댓값 상위 MOVER_N곳
    keyword_shift: KeywordShift | None  # 오늘 · 전날 둘 다 있을 때만


# ---------------------------------------------------------------- 조회


def collect_days(rows: Iterable[tuple]) -> dict[date, DayStat]:
    """HISTORY_SQL 결과를 날짜별 DayStat으로 묶는다. 합계 행이 없는 날은 넣지 않는다."""
    totals: dict[date, tuple] = {}
    companies: dict[date, dict[str, int]] = {}
    for stat_date, company_id, name, count, categories, keywords in rows:
        if company_id is None:
            totals[stat_date] = (count, categories or {}, keywords or [])
        else:
            label = name or f"#{company_id}"
            companies.setdefault(stat_date, {})[label] = int(count)

    days = {}
    for stat_date, (count, categories, keywords) in totals.items():
        days[stat_date] = DayStat(
            stat_date=stat_date,
            article_count=int(count),
            category_counts={key: int(value) for key, value in categories.items()},
            company_counts=companies.get(stat_date, {}),
            keywords=[item.get("keyword", "") for item in keywords],
        )
    return days


def load_comparison(conn, run_date: date, category_order: list[str]) -> Comparison:
    """run_date 기준 14일치 news_stat_daily를 한 번에 읽어 비교한다. 읽기만 한다."""
    first = run_date - timedelta(days=TREND_DAYS - 1)
    rows = conn.execute(HISTORY_SQL, (first, run_date)).fetchall()
    return build_comparison(collect_days(rows), run_date, category_order)


# ---------------------------------------------------------------- 계산


def summarize_period(days: dict[date, DayStat], start: date, end: date) -> Period:
    """start ~ end(포함) 구간의 합. 데이터가 없는 날은 missing에 모은다."""
    article_count = 0
    categories: dict[str, int] = {}
    companies: dict[str, int] = {}
    present = 0
    missing = []
    current = start
    while current <= end:
        day = days.get(current)
        if day is None:
            missing.append(current)
        else:
            present += 1
            article_count += day.article_count
            for key, value in day.category_counts.items():
                categories[key] = categories.get(key, 0) + value
            for key, value in day.company_counts.items():
                companies[key] = companies.get(key, 0) + value
        current += timedelta(days=1)
    return Period(start, end, present, missing, article_count, categories, companies)


def _category_names(order: list[str], *counts: dict[str, int]) -> list[str]:
    """설정 순서 + 설정에 없는 키(이름순)."""
    extras = sorted({key for count in counts for key in count} - set(order))
    return list(order) + extras


def _day_changes(today: DayStat, yesterday: DayStat | None, names: list[str]) -> list[Change]:
    """전날 대비. 전날 데이터가 없으면 previous=None (비교 불가)."""
    changes = [Change("전체", today.article_count, yesterday.article_count if yesterday else None)]
    for name in names:
        previous = yesterday.category_counts.get(name, 0) if yesterday else None
        changes.append(Change(name, today.category_counts.get(name, 0), previous))
    return changes


def _week_changes(recent: Period, prior: Period, names: list[str]) -> list[Change]:
    """하루 평균 기준 전주 대비. 이전 기간에 데이터가 없으면 비교 불가."""
    changes = [
        Change(
            "전체", recent.average(recent.article_count) or 0, prior.average(prior.article_count)
        )
    ]
    for name in names:
        changes.append(
            Change(
                name,
                recent.average(recent.category_counts.get(name, 0)) or 0,
                prior.average(prior.category_counts.get(name, 0)),
            )
        )
    return changes


def _company_movers(recent: Period, prior: Period) -> list[Change]:
    """하루 평균 증감이 큰 기업. 이전 기간 데이터가 없으면 빈 목록."""
    if not prior.days or not recent.days:
        return []
    names = set(recent.company_counts) | set(prior.company_counts)
    changes = [
        Change(
            name,
            recent.average(recent.company_counts.get(name, 0)),
            prior.average(prior.company_counts.get(name, 0)),
        )
        for name in names
    ]
    changes = [change for change in changes if change.delta]
    changes.sort(key=lambda change: (-abs(change.delta), change.label))
    return changes[:MOVER_N]


def keyword_shift(today: DayStat, yesterday: DayStat) -> KeywordShift:
    """두 날의 상위 키워드 비교. 순위는 1부터."""
    today_rank = {keyword: rank for rank, keyword in enumerate(today.keywords, start=1)}
    yesterday_rank = {keyword: rank for rank, keyword in enumerate(yesterday.keywords, start=1)}
    return KeywordShift(
        entered=[keyword for keyword in today.keywords if keyword not in yesterday_rank],
        dropped=[keyword for keyword in yesterday.keywords if keyword not in today_rank],
        rank_changes=[
            (keyword, yesterday_rank[keyword], today_rank[keyword])
            for keyword in today.keywords
            if keyword in yesterday_rank and yesterday_rank[keyword] != today_rank[keyword]
        ],
    )


def build_comparison(
    days: dict[date, DayStat], run_date: date, category_order: list[str]
) -> Comparison:
    """날짜별 통계로 전날 · 전주 비교를 만든다. DB 없이 계산만 한다."""
    today = days.get(run_date)
    yesterday = days.get(run_date - timedelta(days=1))
    recent = summarize_period(days, run_date - timedelta(days=DAYS_PER_PERIOD - 1), run_date)
    prior = summarize_period(
        days,
        run_date - timedelta(days=2 * DAYS_PER_PERIOD - 1),
        run_date - timedelta(days=DAYS_PER_PERIOD),
    )
    names = _category_names(
        category_order,
        today.category_counts if today else {},
        yesterday.category_counts if yesterday else {},
        recent.category_counts,
        prior.category_counts,
    )
    trend = []
    for offset in range(TREND_DAYS - 1, -1, -1):
        day = run_date - timedelta(days=offset)
        trend.append((day, days[day].article_count if day in days else None))

    return Comparison(
        run_date=run_date,
        today=today,
        yesterday=yesterday,
        recent=recent,
        prior=prior,
        trend=trend,
        day_changes=_day_changes(today, yesterday, names) if today else [],
        week_changes=_week_changes(recent, prior, names),
        company_movers=_company_movers(recent, prior),
        keyword_shift=keyword_shift(today, yesterday) if today and yesterday else None,
    )
