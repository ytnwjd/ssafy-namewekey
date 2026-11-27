"""일별 리포트: 조회 · 대조 · 원자적 저장 · PDF 생성. DB는 가짜 커넥션으로 대신한다."""

from datetime import date, datetime, timezone

import pytest

from report import daily_report
from report.commentary import Commentary
from report.daily_report import (
    ReportDataMissing,
    build_checks,
    generate_report,
    load_report_data,
    order_categories,
    report_path,
    resolve_font_path,
    write_atomic,
)

RUN_DATE = date(2026, 11, 26)
COMPUTED_AT = datetime(2026, 11, 26, 16, 5, tzinfo=timezone.utc)
ORDER = ["규제·소송", "투자·M&A", "실적", "채용", "인사·조직", "신사업·기술", "기타"]


def _counts(**values):
    """7개 카테고리를 모두 채운 category_counts. 주지 않은 카테고리는 0."""
    return {name: values.get(name, 0) for name in ORDER}


def _row(company_id, name, count, counts, keywords=(), skills=()):
    """STAT_SQL 결과 한 행과 같은 모양의 tuple."""
    return (company_id, name, count, counts, list(keywords), list(skills), COMPUTED_AT)


NORMAL_ROWS = [
    _row(
        None,
        None,
        5,
        {
            "실적": 2,
            "채용": 1,
            "신사업·기술": 2,
            "규제·소송": 0,
            "투자·M&A": 0,
            "인사·조직": 0,
            "기타": 0,
        },
        keywords=[{"keyword": "반도체", "count": 3}, {"keyword": "AI", "count": 2}],
        skills=[{"slug": "python", "count": 1}],
    ),
    _row(2, "카카오", 2, {"채용": 1, "실적": 1}),
    _row(1, "네이버", 3, {"실적": 2, "신사업·기술": 1}),
]

EMPTY_ROWS = [_row(None, None, 0, _counts())]


class FakeCursor:
    """fetchall · fetchone만 있는 가짜 커서."""

    def __init__(self, rows=None, one=None):
        self.rows = rows or []
        self.one = one

    def fetchall(self):
        return self.rows

    def fetchone(self):
        return self.one


class FakeConn:
    """STAT_SQL · INPUT_COUNT_SQL · HISTORY_SQL(기간 비교)을 흉내 낸다."""

    def __init__(self, stat_rows, input_count, history_rows=()):
        self.stat_rows = stat_rows
        self.input_count = input_count
        self.history_rows = list(history_rows)
        self.calls = []

    def execute(self, sql, params):
        self.calls.append((sql, params))
        if "BETWEEN" in sql:
            return FakeCursor(rows=self.history_rows)
        if "news_stat_daily" in sql:
            return FakeCursor(rows=self.stat_rows)
        return FakeCursor(one=(self.input_count,))

    def close(self):
        pass


def _font_or_skip():
    """한글 TTF 경로. 글꼴이 없는 환경이면 PDF 테스트를 건너뛴다."""
    try:
        return resolve_font_path()
    except FileNotFoundError:
        pytest.skip("Korean TTF font not installed")


# ---------------------------------------------------------------- 조회 · 대조


def test_load_report_data_sorts_companies_and_queries_kst_window():
    conn = FakeConn(NORMAL_ROWS, input_count=5)

    data = load_report_data(conn, RUN_DATE, category_order=ORDER)

    assert data.total.article_count == 5
    assert [row.company_name for row in data.companies] == ["네이버", "카카오"]
    assert data.input_count == 5
    _, input_params = conn.calls[1]
    assert input_params == (
        datetime(2026, 11, 25, 15, tzinfo=timezone.utc),
        datetime(2026, 11, 26, 15, tzinfo=timezone.utc),
    )


def test_missing_total_row_means_batch_did_not_run():
    conn = FakeConn([], input_count=0)

    with pytest.raises(ReportDataMissing):
        load_report_data(conn, RUN_DATE, category_order=ORDER)


def test_order_categories_keeps_config_order_and_fills_zero():
    ordered = order_categories({"기타": 1, "채용": 2}, ORDER)

    assert [name for name, _ in ordered] == ORDER
    assert dict(ordered)["실적"] == 0


def test_order_categories_appends_unknown_keys():
    ordered = order_categories({"새분류": 1}, ORDER)

    assert ordered[-1] == ("새분류", 1)


def test_checks_all_pass_for_consistent_data():
    data = load_report_data(FakeConn(NORMAL_ROWS, input_count=5), RUN_DATE, category_order=ORDER)

    assert all(check.ok for check in build_checks(data))


def test_check_flags_input_count_mismatch():
    data = load_report_data(FakeConn(NORMAL_ROWS, input_count=6), RUN_DATE, category_order=ORDER)

    checks = build_checks(data)

    assert not checks[0].ok
    assert checks[1].ok


def test_check_flags_company_count_above_total():
    rows = [NORMAL_ROWS[0], _row(1, "네이버", 9, {"실적": 9})]
    data = load_report_data(FakeConn(rows, input_count=5), RUN_DATE, category_order=ORDER)

    assert not build_checks(data)[2].ok


def test_empty_input_passes_checks():
    data = load_report_data(FakeConn(EMPTY_ROWS, input_count=0), RUN_DATE, category_order=ORDER)

    assert data.is_empty
    assert all(check.ok for check in build_checks(data))


# ---------------------------------------------------------------- 저장


def test_report_path_uses_run_date():
    assert report_path("out", RUN_DATE).name == "daily_report_20261126.pdf"


def test_write_atomic_replaces_file_and_leaves_no_tmp(tmp_path):
    path = tmp_path / "reports" / "daily_report_20261126.pdf"

    write_atomic(path, lambda tmp: tmp.write_bytes(b"new"))

    assert path.read_bytes() == b"new"
    assert list(path.parent.iterdir()) == [path]


def test_write_atomic_failure_keeps_previous_file(tmp_path):
    path = tmp_path / "daily_report_20261126.pdf"
    path.write_bytes(b"old")

    def broken(tmp):
        tmp.write_bytes(b"partial")
        raise OSError("disk full")

    with pytest.raises(OSError):
        write_atomic(path, broken)

    assert path.read_bytes() == b"old"
    assert list(tmp_path.iterdir()) == [path]


# ---------------------------------------------------------------- PDF


def test_resolve_font_path_reports_missing_configured_font(tmp_path):
    with pytest.raises(FileNotFoundError):
        resolve_font_path(str(tmp_path / "missing.ttf"))


@pytest.mark.parametrize("rows, input_count", [(NORMAL_ROWS, 5), (EMPTY_ROWS, 0), (NORMAL_ROWS, 6)])
def test_generate_report_writes_pdf(tmp_path, monkeypatch, rows, input_count):
    font_path = _font_or_skip()
    monkeypatch.setattr(daily_report, "load_category_order", lambda: ORDER)

    path = generate_report(
        FakeConn(rows, input_count), RUN_DATE, tmp_path, font_path, now=COMPUTED_AT
    )

    assert path == tmp_path / "daily_report_20261126.pdf"
    assert path.read_bytes().startswith(b"%PDF")


def test_rerun_replaces_same_file(tmp_path, monkeypatch):
    font_path = _font_or_skip()
    monkeypatch.setattr(daily_report, "load_category_order", lambda: ORDER)

    first = generate_report(
        FakeConn(NORMAL_ROWS, 5), RUN_DATE, tmp_path, font_path, now=COMPUTED_AT
    )
    second = generate_report(
        FakeConn(EMPTY_ROWS, 0), RUN_DATE, tmp_path, font_path, now=COMPUTED_AT
    )

    assert first == second
    assert sorted(p.name for p in tmp_path.iterdir()) == ["daily_report_20261126.pdf"]


def test_main_returns_1_when_batch_did_not_run(monkeypatch, tmp_path):
    monkeypatch.setattr("storage.db.get_connection", lambda: FakeConn([], 0))
    monkeypatch.setattr(daily_report, "resolve_font_path", lambda _configured: "unused.ttf")
    monkeypatch.setattr("common.logging_setup.setup_logging", lambda *_args, **_kwargs: None)

    assert daily_report.main(["--run-date", "2026-11-26", "--report-dir", str(tmp_path)]) == 1
    assert list(tmp_path.iterdir()) == []


# ---------------------------------------------------------------- 기간 비교 · 해설 (F806)


def _history(days=14, missing=(3,)):
    """RUN_DATE까지 days일치 합계 행. missing은 RUN_DATE에서 며칠 전이 비었는지."""
    rows = []
    for offset in range(days):
        if offset in missing:
            continue
        day = date.fromordinal(RUN_DATE.toordinal() - offset)
        count = 3 + offset % 4
        rows.append((day, None, None, count, _counts(실적=count), [{"keyword": f"k{offset % 3}"}]))
        rows.append((day, 1, "네이버", count - 1, {}, []))
    return rows


def test_generate_report_passes_comparison_to_explain(tmp_path, monkeypatch):
    font_path = _font_or_skip()
    monkeypatch.setattr(daily_report, "load_category_order", lambda: ORDER)
    seen = []

    def explain(comparison):
        seen.append(comparison)
        return Commentary("기사가 늘었습니다.", model="gpt-6-luna")

    conn = FakeConn(NORMAL_ROWS, 5, history_rows=_history())
    path = generate_report(conn, RUN_DATE, tmp_path, font_path, now=COMPUTED_AT, explain=explain)

    assert path.read_bytes().startswith(b"%PDF")
    assert seen[0].recent.days == 6  # 3일 전이 비어 있음
    assert seen[0].yesterday is not None


@pytest.mark.parametrize(
    "commentary",
    [Commentary("해설 <문장> & 숫자", model="gpt-6-luna"), Commentary(None, "GMS 호출 실패")],
)
def test_generate_report_writes_pdf_with_or_without_commentary(tmp_path, monkeypatch, commentary):
    font_path = _font_or_skip()
    monkeypatch.setattr(daily_report, "load_category_order", lambda: ORDER)

    path = generate_report(
        FakeConn(NORMAL_ROWS, 5, history_rows=_history()),
        RUN_DATE,
        tmp_path,
        font_path,
        now=COMPUTED_AT,
        explain=lambda _comparison: commentary,
    )

    assert path.read_bytes().startswith(b"%PDF")
