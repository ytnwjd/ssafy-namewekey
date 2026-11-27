"""기간 비교 계산 (batch-contract.md "기간 비교"). DB 없이 DayStat으로 계산만 확인한다."""

from datetime import date, timedelta

from report.period_compare import (
    TREND_DAYS,
    Change,
    DayStat,
    build_comparison,
    collect_days,
    load_comparison,
)

RUN_DATE = date(2026, 11, 20)
ORDER = ["실적", "채용", "기타"]


def _day(offset, count, categories=None, companies=None, keywords=()):
    """RUN_DATE - offset일의 DayStat."""
    return DayStat(
        stat_date=RUN_DATE - timedelta(days=offset),
        article_count=count,
        category_counts=categories if categories is not None else {"기타": count},
        company_counts=companies or {},
        keywords=list(keywords),
    )


def _days(*stats):
    """DayStat 여러 개를 build_comparison 입력(날짜 → DayStat)으로 묶는다."""
    return {stat.stat_date: stat for stat in stats}


# ---------------------------------------------------------------- Change


def test_rate_text_handles_zero_and_missing_base():
    assert Change("x", 6, 4).rate_text == "+50.0%"
    assert Change("x", 3, 0).rate_text == "신규"
    assert Change("x", 0, 0).rate_text == "-"
    assert Change("x", 3, None).rate_text == "비교 불가"
    assert Change("x", 3, None).delta is None


# ---------------------------------------------------------------- 전날 대비


def test_day_changes_compare_with_yesterday():
    days = _days(
        _day(0, 6, {"실적": 4, "채용": 2}),
        _day(1, 4, {"실적": 1, "채용": 3}),
    )

    comparison = build_comparison(days, RUN_DATE, ORDER)

    by_label = {change.label: change for change in comparison.day_changes}
    assert (by_label["전체"].current, by_label["전체"].previous) == (6, 4)
    assert by_label["실적"].delta == 3
    assert by_label["기타"].rate_text == "-"


def test_missing_yesterday_is_not_counted_as_zero():
    comparison = build_comparison(_days(_day(0, 6)), RUN_DATE, ORDER)

    assert comparison.yesterday is None
    assert comparison.day_changes[0].rate_text == "비교 불가"
    assert comparison.keyword_shift is None


def test_empty_input_day_counts_as_zero():
    comparison = build_comparison(_days(_day(0, 5), _day(1, 0)), RUN_DATE, ORDER)

    assert comparison.yesterday is not None
    assert comparison.day_changes[0].rate_text == "신규"


# ---------------------------------------------------------------- 전주 대비


def test_week_compares_daily_average_and_skips_missing_days():
    # 최근 7일: 7일 모두 10건 → 평균 10
    # 이전 7일: 데이터 2일(4건, 6건)만 있음 → 평균 5 (빈 5일은 0으로 치지 않음)
    recent = [_day(offset, 10) for offset in range(7)]
    prior = [_day(7, 4), _day(10, 6)]

    comparison = build_comparison(_days(*recent, *prior), RUN_DATE, ORDER)

    assert comparison.recent.days == 7
    assert comparison.prior.days == 2
    assert len(comparison.prior.missing) == 5
    total = comparison.week_changes[0]
    assert (total.current, total.previous) == (10, 5)
    assert total.rate_text == "+100.0%"


def test_week_without_prior_data_is_not_comparable():
    comparison = build_comparison(_days(_day(0, 3)), RUN_DATE, ORDER)

    assert comparison.week_changes[0].rate_text == "비교 불가"
    assert comparison.company_movers == []


def test_company_movers_sorted_by_absolute_change():
    recent = [_day(0, 5, companies={"네이버": 7, "카카오": 1, "토스": 2})]
    prior = [_day(7, 5, companies={"네이버": 1, "카카오": 5, "토스": 2})]

    comparison = build_comparison(_days(*recent, *prior), RUN_DATE, ORDER)

    assert [change.label for change in comparison.company_movers] == ["네이버", "카카오"]


# ---------------------------------------------------------------- 키워드 · 추이


def test_keyword_shift_uses_rank_membership():
    days = _days(
        _day(0, 3, keywords=["AI", "반도체", "클라우드"]),
        _day(1, 3, keywords=["반도체", "AI", "보안"]),
    )

    shift = build_comparison(days, RUN_DATE, ORDER).keyword_shift

    assert shift.entered == ["클라우드"]
    assert shift.dropped == ["보안"]
    assert ("AI", 2, 1) in shift.rank_changes


def test_trend_has_fixed_length_with_gaps():
    comparison = build_comparison(_days(_day(0, 3), _day(2, 1)), RUN_DATE, ORDER)

    assert len(comparison.trend) == TREND_DAYS
    assert comparison.trend[-1] == (RUN_DATE, 3)
    assert comparison.trend[-2] == (RUN_DATE - timedelta(days=1), None)


def test_unknown_category_is_appended_after_config_order():
    comparison = build_comparison(_days(_day(0, 1, {"새분류": 1})), RUN_DATE, ORDER)

    assert [change.label for change in comparison.day_changes] == ["전체", *ORDER, "새분류"]


# ---------------------------------------------------------------- 조회


def test_collect_days_skips_dates_without_total_row():
    rows = [
        (RUN_DATE, None, None, 2, {"실적": 2}, [{"keyword": "AI", "count": 2}]),
        (RUN_DATE, 1, "네이버", 2, {"실적": 2}, []),
        (RUN_DATE - timedelta(days=1), 1, "네이버", 1, {}, []),  # 합계 행 없음
    ]

    days = collect_days(rows)

    assert list(days) == [RUN_DATE]
    assert days[RUN_DATE].company_counts == {"네이버": 2}
    assert days[RUN_DATE].keywords == ["AI"]


def test_load_comparison_reads_14_days_in_one_query():
    class Conn:
        """HISTORY_SQL 파라미터만 기록하는 가짜 커넥션."""

        def __init__(self):
            self.params = None

        def execute(self, sql, params):
            self.params = params
            return self

        def fetchall(self):
            return []

    conn = Conn()
    load_comparison(conn, RUN_DATE, ORDER)

    assert conn.params == (RUN_DATE - timedelta(days=TREND_DAYS - 1), RUN_DATE)
