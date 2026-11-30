"""기업 뉴스 일별 리포트 PDF 생성 (8회차 F803 · F804).

news_stat_daily(Spark 결과) 조회 → 입력 건수 대조 → PDF 생성 → 임시 파일에 쓴 뒤 최종 경로로 교체.
계약: data/docs/batch-contract.md

F806 기간 비교 · AI 해설: report/period_compare.py, report/commentary.py

실행: python -m report.daily_report --run-date 2026-11-26
  - --run-date를 빼면 전날(KST)을 처리한다.
  - 그 날짜의 합계 행이 없으면(배치 미실행) PDF를 만들지 않고 exit 1.
  - 대조가 어긋나면 PDF에 "불일치"로 표시하고 경고 로그를 남긴다 (exit 0).
  - AI 해설을 만들지 못해도 PDF는 만든다 (exit 0).
"""

import argparse
import functools
import logging
import math
import os
import sys
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from xml.sax.saxutils import escape

import yaml
from reportlab.graphics.charts.barcharts import HorizontalBarChart, VerticalBarChart
from reportlab.graphics.shapes import Drawing
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from common.batch_window import KST, BatchWindow, default_run_date, format_utc, window_for
from report.commentary import Commentary, generate_commentary
from report.period_compare import (
    DAYS_PER_PERIOD,
    TREND_DAYS,
    Change,
    Comparison,
    Period,
    load_comparison,
)

logger = logging.getLogger(__name__)

CONFIG_DIR = Path(__file__).resolve().parents[1] / "config"
TOP_N = 10

FONT_NAME = "ReportKorean"
# REPORT_FONT_PATH가 없을 때 찾는 순서: Linux(fonts-nanum) → Windows 나눔고딕 → 맑은고딕
FONT_CANDIDATES = (
    "/usr/share/fonts/truetype/nanum/NanumGothic.ttf",
    "C:/Windows/Fonts/NanumGothic.ttf",
    "C:/Windows/Fonts/malgun.ttf",
)

ACCENT = colors.HexColor("#16A085")
MUTED = colors.HexColor("#6B7280")
LINE = colors.HexColor("#D1D5DB")
HEADER_BG = colors.HexColor("#F3F4F6")
BAD = colors.HexColor("#C0392B")

STAT_SQL = """
    SELECT s.company_id, c.name, s.article_count, s.category_counts,
           s.top_keywords, s.top_skills, s.computed_at
    FROM news_stat_daily s
    LEFT JOIN company c ON c.id = s.company_id
    WHERE s.stat_date = %s
    ORDER BY s.company_id NULLS FIRST
"""

# batch-contract.md "입력 조회 (기준 쿼리)"와 같은 조건
INPUT_COUNT_SQL = """
    SELECT count(*)
    FROM news_article
    WHERE collected_at >= %s
      AND collected_at < %s
"""


class ReportDataMissing(Exception):
    """그 날짜의 news_stat_daily 합계 행이 없음 (배치가 아직 안 돌았거나 실패함)."""


@dataclass(frozen=True)
class StatRow:
    """news_stat_daily 한 행. company_id가 None이면 그 날짜의 전체 합계 행."""

    company_id: int | None
    company_name: str | None
    article_count: int
    category_counts: dict
    top_keywords: list
    top_skills: list
    computed_at: datetime


@dataclass(frozen=True)
class Check:
    """입력 · 결과 대조 한 항목. ok가 False면 PDF에 불일치로 표시한다."""

    label: str
    expected: str
    actual: str
    ok: bool


@dataclass(frozen=True)
class ReportData:
    """PDF 한 부를 그리는 데 필요한 값 묶음."""

    window: BatchWindow
    total: StatRow  # company_id NULL 행
    companies: list[StatRow]  # 기사 수 내림차순, 같으면 기업명 오름차순
    input_count: int  # 기준 쿼리로 다시 센 입력 기사 수
    categories: list[tuple[str, int]]  # categories.yaml 순서

    @property
    def is_empty(self) -> bool:
        """처리 기간에 수집된 기사가 0건인 날."""
        return self.total.article_count == 0


# ---------------------------------------------------------------- 데이터


def load_category_order(path: Path = CONFIG_DIR / "categories.yaml") -> list[str]:
    """categories.yaml의 카테고리 순서 + default(기타). jsonb는 키 순서를 보존하지 않아서 따로 읽는다."""
    with open(path, encoding="utf-8") as f:
        config = yaml.safe_load(f) or {}
    names = [item["name"] for item in config.get("categories", [])]
    default = config.get("default", "기타")
    if default not in names:
        names.append(default)
    return names


def order_categories(counts: dict, order: list[str]) -> list[tuple[str, int]]:
    """정해진 순서로 7개 카테고리를 모두 돌려준다. 사전에 없는 키가 있으면 뒤에 붙인다."""
    ordered = [(name, int(counts.get(name, 0))) for name in order]
    extras = sorted(key for key in counts if key not in order)
    return ordered + [(key, int(counts[key])) for key in extras]


def load_report_data(conn, run_date: date, category_order: list[str] | None = None) -> ReportData:
    """그 날짜의 통계 행과 입력 건수를 읽는다. 읽기만 한다."""
    window = window_for(run_date)
    rows = [StatRow(*row) for row in conn.execute(STAT_SQL, (run_date,)).fetchall()]

    totals = [row for row in rows if row.company_id is None]
    if not totals:
        raise ReportDataMissing(f"news_stat_daily has no total row for {run_date.isoformat()}")
    total = totals[0]

    companies = sorted(
        (row for row in rows if row.company_id is not None),
        key=lambda row: (-row.article_count, row.company_name or ""),
    )
    input_count = conn.execute(INPUT_COUNT_SQL, (window.start, window.end)).fetchone()[0]
    order = category_order if category_order is not None else load_category_order()

    return ReportData(
        window=window,
        total=total,
        companies=companies,
        input_count=int(input_count),
        categories=order_categories(total.category_counts or {}, order),
    )


def build_checks(data: ReportData) -> list[Check]:
    """batch-contract.md "대조 규칙" 중 리포트에서 확인할 수 있는 항목."""
    total = data.total.article_count
    category_sum = sum(count for _, count in data.categories)
    out_of_range = [row for row in data.companies if not 1 <= row.article_count <= total]

    return [
        Check(
            "입력 조회 건수 = 합계 행 기사 수",
            expected=f"{data.input_count}",
            actual=f"{total}",
            ok=data.input_count == total,
        ),
        Check(
            "카테고리별 합 = 합계 행 기사 수",
            expected=f"{total}",
            actual=f"{category_sum}",
            ok=category_sum == total,
        ),
        Check(
            "기업별 기사 수가 1 ~ 합계 범위",
            expected=f"1 ~ {total}" if total else "기업 행 없음",
            actual=(
                f"{len(out_of_range)}곳 벗어남"
                if out_of_range
                else ("모두 범위 안" if data.companies else "기업 행 없음")
            ),
            ok=not out_of_range,
        ),
    ]


# ---------------------------------------------------------------- PDF


def resolve_font_path(configured: str | None = None) -> str:
    """한글 TTF 경로. 설정값이 있으면 그것만 쓰고, 없으면 후보를 순서대로 찾는다."""
    candidates = (configured,) if configured else FONT_CANDIDATES
    for candidate in candidates:
        if candidate and Path(candidate).is_file():
            return candidate
    raise FileNotFoundError(
        "Korean TTF font not found. Install fonts-nanum or set REPORT_FONT_PATH "
        f"(tried: {', '.join(c for c in candidates if c)})"
    )


def _bold_variant(font_path: str) -> str:
    """같은 폴더의 굵은 글꼴. 없으면 보통 글꼴을 그대로 쓴다."""
    path = Path(font_path)
    for name in (f"{path.stem}Bold{path.suffix}", f"{path.stem}bd{path.suffix}"):
        if (path.parent / name).is_file():
            return str(path.parent / name)
    return font_path


def register_font(font_path: str) -> None:
    """한글 글꼴을 등록한다. <b>를 쓰려면 굵은 글꼴까지 family로 묶어야 한다."""
    if FONT_NAME in pdfmetrics.getRegisteredFontNames():
        return
    bold_name = f"{FONT_NAME}-Bold"
    pdfmetrics.registerFont(TTFont(FONT_NAME, font_path))
    pdfmetrics.registerFont(TTFont(bold_name, _bold_variant(font_path)))
    pdfmetrics.registerFontFamily(
        FONT_NAME, normal=FONT_NAME, bold=bold_name, italic=FONT_NAME, boldItalic=bold_name
    )


def _styles() -> dict[str, ParagraphStyle]:
    """문단 스타일. 한글 줄바꿈을 위해 wordWrap=CJK를 쓴다."""
    base = ParagraphStyle("base", fontName=FONT_NAME, fontSize=9.5, leading=14, wordWrap="CJK")
    return {
        "title": ParagraphStyle("title", parent=base, fontSize=18, leading=24),
        "subtitle": ParagraphStyle("subtitle", parent=base, fontSize=11, textColor=MUTED),
        "h2": ParagraphStyle(
            "h2",
            parent=base,
            fontSize=12.5,
            leading=18,
            spaceBefore=12,
            spaceAfter=6,
            textColor=ACCENT,
            keepWithNext=1,  # 제목만 쪽 끝에 남지 않게
        ),
        "body": base,
        "h3": ParagraphStyle(
            "h3",
            parent=base,
            fontSize=10.5,
            leading=15,
            spaceBefore=8,
            spaceAfter=4,
            keepWithNext=1,
        ),
        "note": ParagraphStyle("note", parent=base, fontSize=8, leading=11, textColor=MUTED),
    }


def _fmt_kst(dt: datetime) -> str:
    """UTC 시각을 KST 문자열로 바꾼다 (PDF 표시용)."""
    return dt.astimezone(KST).strftime("%Y-%m-%d %H:%M:%S KST")


def _table(
    rows: list[list], col_widths: list[float], header: bool = True, bad_rows: tuple = ()
) -> Table:
    """공통 표. header면 첫 행에 배경을 깔고, bad_rows의 행은 빨간 글자로 칠한다."""
    table = Table(rows, colWidths=col_widths, hAlign="LEFT")
    style = [
        ("FONTNAME", (0, 0), (-1, -1), FONT_NAME),
        ("FONTSIZE", (0, 0), (-1, -1), 8.5),
        ("GRID", (0, 0), (-1, -1), 0.4, LINE),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING", (0, 0), (-1, -1), 3),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
    ]
    if header:
        style.append(("BACKGROUND", (0, 0), (-1, 0), HEADER_BG))
    for index in bad_rows:
        style.append(("TEXTCOLOR", (0, index), (-1, index), BAD))
    table.setStyle(TableStyle(style))
    return table


def _bar_chart(items: list[tuple[str, int]], width: float = 160 * mm) -> Drawing:
    """가로 막대 차트. 첫 항목이 맨 위에 오게 뒤집어서 그린다."""
    bar_height = 15
    labels = [label for label, _ in reversed(items)]
    values = [value for _, value in reversed(items)]
    peak = max(values, default=0)
    step = max(1, math.ceil(peak / 5))

    chart = HorizontalBarChart()
    chart.x, chart.y = 32 * mm, 14
    chart.width, chart.height = width - 44 * mm, bar_height * len(items)
    chart.data = [values]
    chart.bars[0].fillColor = ACCENT
    chart.bars[0].strokeColor = None
    chart.barWidth = bar_height * 0.6
    chart.categoryAxis.categoryNames = labels
    chart.categoryAxis.labels.fontName = FONT_NAME
    chart.categoryAxis.labels.fontSize = 8
    chart.categoryAxis.labels.boxAnchor = "e"
    chart.categoryAxis.labels.dx = -4
    chart.categoryAxis.strokeColor = LINE
    chart.valueAxis.valueMin = 0
    chart.valueAxis.valueMax = step * max(1, math.ceil(peak / step))
    chart.valueAxis.valueStep = step
    chart.valueAxis.labels.fontName = FONT_NAME
    chart.valueAxis.labels.fontSize = 7
    chart.valueAxis.labelTextFormat = "%d"
    chart.valueAxis.strokeColor = LINE
    chart.barLabelFormat = "%d"
    chart.barLabels.fontName = FONT_NAME
    chart.barLabels.fontSize = 7
    chart.barLabels.boxAnchor = "w"
    chart.barLabels.dx = 3

    drawing = Drawing(width, chart.height + 24)
    drawing.add(chart)
    return drawing


def _trend_chart(trend: list[tuple[date, int | None]], width: float = 170 * mm) -> Drawing:
    """일별 기사 수 세로 막대. 데이터가 없는 날은 막대를 그리지 않는다."""
    values = [count for _, count in trend]
    peak = max((value for value in values if value is not None), default=0)
    step = max(1, math.ceil(peak / 5))

    chart = VerticalBarChart()
    chart.x, chart.y = 12 * mm, 16
    chart.width, chart.height = width - 16 * mm, 45 * mm
    chart.data = [values]
    chart.bars[0].fillColor = ACCENT
    chart.bars[0].strokeColor = None
    chart.categoryAxis.categoryNames = [f"{day:%m/%d}" for day, _ in trend]
    chart.categoryAxis.labels.fontName = FONT_NAME
    chart.categoryAxis.labels.fontSize = 7
    chart.categoryAxis.strokeColor = LINE
    chart.valueAxis.valueMin = 0
    chart.valueAxis.valueMax = step * max(1, math.ceil(peak / step))
    chart.valueAxis.valueStep = step
    chart.valueAxis.labels.fontName = FONT_NAME
    chart.valueAxis.labels.fontSize = 7
    chart.valueAxis.labelTextFormat = "%d"
    chart.valueAxis.strokeColor = LINE
    chart.barLabelFormat = "%d"
    chart.barLabels.fontName = FONT_NAME
    chart.barLabels.fontSize = 6.5
    chart.barLabels.dy = 4

    drawing = Drawing(width, chart.height + 28)
    drawing.add(chart)
    return drawing


def _num(value: float | None, digits: int) -> str:
    """표 숫자. None이면 '-'."""
    return "-" if value is None else f"{value:.{digits}f}"


def _signed(value: float | None, digits: int) -> str:
    """증감 숫자. 부호를 붙이고 None이면 '-'."""
    return "-" if value is None else f"{value:+.{digits}f}"


def _change_rows(changes: list[Change], header: list[str], digits: int) -> list[list]:
    """Change 목록을 항목 · 비교 대상 · 현재 · 증감 · 증감률 표 행으로 바꾼다.

    첫 행(전체)은 항상 넣고, 나머지는 양쪽 다 0인 항목을 뺀다.
    """
    rows = [header]
    for index, change in enumerate(changes):
        if index and not change.current and not change.previous:
            continue
        rows.append(
            [
                change.label,
                _num(change.previous, digits),
                _num(change.current, digits),
                _signed(change.delta, digits),
                change.rate_text,
            ]
        )
    return rows


def _period_label(period: Period) -> str:
    """기간 표시: 11/14 ~ 11/20 (데이터 7일)."""
    return f"{period.start:%m/%d} ~ {period.end:%m/%d} (데이터 {period.days}일)"


CHANGE_WIDTHS = [45 * mm, 25 * mm, 25 * mm, 25 * mm, 30 * mm]


def build_comparison_story(comparison: Comparison, commentary: Commentary, s: dict) -> list:
    """F806 "기간 비교" · "AI 해설" 섹션. 비교 기간과 계산 기준을 섹션 첫머리에 적는다."""
    recent, prior = comparison.recent, comparison.prior
    run_date = comparison.run_date
    story: list = [
        PageBreak(),
        Paragraph("기간 비교", s["h2"]),
        Paragraph(
            f"전날 대비: {run_date:%m/%d} vs {run_date - timedelta(days=1):%m/%d} 하루씩. "
            f"전주 대비: 최근 {DAYS_PER_PERIOD}일 {_period_label(recent)} vs "
            f"그 전 {DAYS_PER_PERIOD}일 {_period_label(prior)}의 <b>하루 평균</b>. "
            "합계 행이 없는 날(배치 미실행)은 평균에서 빼고, 기사 0건인 날은 0으로 셉니다. "
            "비교 대상이 0이면 증감률 대신 '신규'로 표시하고, 양쪽 다 0인 카테고리는 표에서 뺍니다.",
            s["note"],
        ),
        Spacer(1, 2 * mm),
        Paragraph(f"최근 {TREND_DAYS}일 기사 수", s["h3"]),
        _trend_chart(comparison.trend),
    ]
    missing = [day for day, count in comparison.trend if count is None]
    if missing:
        story.append(
            Paragraph(
                "데이터 없는 날(막대 없음): " + ", ".join(f"{day:%m/%d}" for day in missing),
                s["note"],
            )
        )

    story.append(Paragraph("전날 대비", s["h3"]))
    if comparison.yesterday is None:
        story.append(Paragraph("전날 데이터가 없어 비교하지 못했습니다 (배치 미실행).", s["body"]))
    else:
        rows = _change_rows(comparison.day_changes, ["항목", "전날", "오늘", "증감", "증감률"], 0)
        story.append(_table(rows, CHANGE_WIDTHS))

    story.append(Paragraph("전주 대비 (하루 평균)", s["h3"]))
    if not prior.days:
        story.append(Paragraph("이전 7일에 데이터가 없어 비교하지 못했습니다.", s["body"]))
    else:
        header = ["항목", "이전 7일", "최근 7일", "증감", "증감률"]
        story.append(_table(_change_rows(comparison.week_changes, header, 1), CHANGE_WIDTHS))
        if comparison.company_movers:
            story.append(Spacer(1, 3 * mm))
            header = ["변화가 큰 기업", "이전 7일", "최근 7일", "증감", "증감률"]
            story.append(_table(_change_rows(comparison.company_movers, header, 1), CHANGE_WIDTHS))

    shift = comparison.keyword_shift
    if shift is not None:
        story.append(Paragraph("키워드 순위 변화 (전날 대비)", s["h3"]))
        entered = ", ".join(escape(k) for k in shift.entered) or "없음"
        dropped = ", ".join(escape(k) for k in shift.dropped) or "없음"
        story.append(Paragraph(f"새로 진입: {entered}<br/>순위에서 빠짐: {dropped}", s["body"]))
        story.append(
            Paragraph(
                f"날마다 상위 {TOP_N}개만 저장하므로 건수가 아니라 순위 진입 여부로 비교합니다.",
                s["note"],
            )
        )

    story.append(Paragraph("AI 해설", s["h2"]))
    if commentary.text:
        story.append(Paragraph(escape(commentary.text), s["body"]))
        story.append(
            Paragraph(
                f"GMS {escape(commentary.model)}가 위 표의 숫자만 보고 쓴 문장입니다. "
                "다시 실행하면 문장이 달라질 수 있습니다.",
                s["note"],
            )
        )
    else:
        story.append(Paragraph(escape(commentary.reason or "해설이 없습니다."), s["body"]))
    return story


def _ranked_rows(items: list[dict], key: str, header: list[str]) -> list[list]:
    """[{key, count}] 목록을 순위 · 이름 · 건수 표 행으로 바꾼다. 상위 TOP_N개만."""
    rows = [header]
    for rank, item in enumerate(items[:TOP_N], start=1):
        rows.append([rank, item.get(key, ""), item.get("count", 0)])
    return rows


def build_story(
    data: ReportData,
    checks: list[Check],
    generated_at: datetime,
    comparison: Comparison | None = None,
    commentary: Commentary | None = None,
) -> list:
    """PDF 본문 요소 목록. 순서: 처리 기간 · 요약 · 대조 · 카테고리 · 기업 · 키워드 · 스킬,
    comparison이 있으면 다음 쪽에 기간 비교 · AI 해설.

    빈 입력이면 차트는 그리지 않고 "수집된 기사가 없습니다"로 표시한다.
    """
    s = _styles()
    total = data.total.article_count
    window = data.window
    story: list = [
        Paragraph("기업 뉴스 일별 리포트", s["title"]),
        Paragraph(f"{window.run_date.isoformat()} (KST) · 남의 WeKey 8회차 배치", s["subtitle"]),
        Spacer(1, 6 * mm),
    ]

    end_kst = window.end.astimezone(KST)
    meta = [
        [
            "처리 기간 (KST)",
            f"{window.run_date.isoformat()} 00:00 ~ {end_kst:%Y-%m-%d} 00:00 (시작 포함 · 끝 제외)",
        ],
        ["처리 기간 (UTC)", f"{format_utc(window.start)} ~ {format_utc(window.end)}"],
        ["기준 컬럼", "news_article.collected_at (수집 시각)"],
        ["Spark 계산 시각", _fmt_kst(data.total.computed_at)],
        ["리포트 생성 시각", _fmt_kst(generated_at)],
    ]
    story.append(_table(meta, [32 * mm, 138 * mm], header=False))

    # 요약
    story.append(Paragraph("요약", s["h2"]))
    if data.is_empty:
        story.append(
            Paragraph(
                "이 날짜에 수집된 기사가 없습니다. 배치는 정상 실행되었고 모든 값은 0입니다.",
                s["body"],
            )
        )
    else:
        top_name, top_count = max(data.categories, key=lambda item: item[1])
        story.append(
            Paragraph(
                f"전체 기사 <b>{total}건</b>, 기사가 있는 기업 <b>{len(data.companies)}곳</b>. "
                f"가장 많은 카테고리는 <b>{top_name}</b> ({top_count}건)입니다.",
                s["body"],
            )
        )

    # 대조
    story.append(Paragraph("입력 · 결과 대조", s["h2"]))
    check_rows = [["확인 항목", "기대", "실제", "결과"]]
    bad_rows = []
    for index, check in enumerate(checks, start=1):
        check_rows.append(
            [check.label, check.expected, check.actual, "일치" if check.ok else "불일치"]
        )
        if not check.ok:
            bad_rows.append(index)
    story.append(_table(check_rows, [80 * mm, 32 * mm, 38 * mm, 20 * mm], bad_rows=tuple(bad_rows)))
    story.append(
        Paragraph(
            "입력 조회 건수는 news_article에서 같은 처리 기간으로 다시 센 값입니다.", s["note"]
        )
    )

    # 카테고리
    story.append(Paragraph("카테고리별 기사 수", s["h2"]))
    if not data.is_empty:
        story.append(_bar_chart(data.categories))
    category_rows = [["카테고리", "기사 수", "비율"]]
    for name, count in data.categories:
        ratio = f"{count / total * 100:.1f}%" if total else "-"
        category_rows.append([name, count, ratio])
    story.append(_table(category_rows, [60 * mm, 30 * mm, 30 * mm]))

    # 기업
    story.append(Paragraph(f"기업별 기사 수 (상위 {TOP_N}곳)", s["h2"]))
    if not data.companies:
        story.append(Paragraph("기업이 연결된 기사가 없습니다.", s["body"]))
    else:
        top_companies = data.companies[:TOP_N]
        story.append(
            _bar_chart(
                [
                    (row.company_name or f"#{row.company_id}", row.article_count)
                    for row in top_companies
                ]
            )
        )
        company_rows = [["순위", "기업", "기사 수", "가장 많은 카테고리"]]
        for rank, row in enumerate(top_companies, start=1):
            counts = row.category_counts or {}
            top_category = (
                max(counts.items(), key=lambda item: item[1])[0] if any(counts.values()) else "-"
            )
            company_rows.append(
                [rank, row.company_name or f"#{row.company_id}", row.article_count, top_category]
            )
        story.append(_table(company_rows, [16 * mm, 60 * mm, 25 * mm, 50 * mm]))
        story.append(
            Paragraph(
                f"기업 {len(data.companies)}곳 중 상위 {len(top_companies)}곳. "
                "기사 하나에 기업이 여러 개면 각 기업에 1건씩 셉니다.",
                s["note"],
            )
        )

    # 키워드
    story.append(Paragraph(f"반복 키워드 (상위 {TOP_N}개)", s["h2"]))
    if data.total.top_keywords:
        story.append(
            _table(
                _ranked_rows(data.total.top_keywords, "keyword", ["순위", "키워드", "기사 수"]),
                [16 * mm, 70 * mm, 25 * mm],
            )
        )
        story.append(
            Paragraph(
                "기업명(별칭 포함)은 빼고 셉니다. 기사 수 = 그 키워드가 들어 있는 기사 수.",
                s["note"],
            )
        )
    else:
        story.append(Paragraph("집계된 키워드가 없습니다.", s["body"]))

    # 스킬
    story.append(Paragraph(f"스킬 언급 (상위 {TOP_N}개)", s["h2"]))
    if data.total.top_skills:
        story.append(
            _table(
                _ranked_rows(data.total.top_skills, "slug", ["순위", "스킬", "기사 수"]),
                [16 * mm, 70 * mm, 25 * mm],
            )
        )
        story.append(
            Paragraph(
                "config/skills.yaml의 스킬 · 별칭을 기사 제목 · 요약에서 찾은 결과입니다.",
                s["note"],
            )
        )
    else:
        story.append(Paragraph("언급된 스킬이 없습니다.", s["body"]))

    if comparison is not None:
        commentary = commentary or Commentary(None, "해설이 없습니다.")
        story.extend(build_comparison_story(comparison, commentary, s))
    return story


def _draw_footer(canvas, doc) -> None:
    """모든 쪽 아래에 리포트 이름과 쪽 번호를 그린다."""
    canvas.saveState()
    canvas.setFont(FONT_NAME, 7.5)
    canvas.setFillColor(MUTED)
    canvas.drawString(doc.leftMargin, 10 * mm, "남의 WeKey · 기업 뉴스 일별 리포트")
    canvas.drawRightString(A4[0] - doc.rightMargin, 10 * mm, f"{doc.page}")
    canvas.restoreState()


def render_pdf(
    data: ReportData,
    checks: list[Check],
    out_path: Path,
    generated_at: datetime,
    font_path: str,
    comparison: Comparison | None = None,
    commentary: Commentary | None = None,
) -> None:
    """A4 PDF를 out_path에 쓴다. 최종 경로 교체는 write_atomic이 맡는다."""
    register_font(font_path)
    doc = SimpleDocTemplate(
        str(out_path),
        pagesize=A4,
        leftMargin=20 * mm,
        rightMargin=20 * mm,
        topMargin=18 * mm,
        bottomMargin=18 * mm,
        title=f"기업 뉴스 일별 리포트 {data.window.run_date.isoformat()}",
        author="nameWekey batch",
    )
    doc.build(
        build_story(data, checks, generated_at, comparison, commentary),
        onFirstPage=_draw_footer,
        onLaterPages=_draw_footer,
    )


# ---------------------------------------------------------------- 저장 · 실행


def report_path(report_dir: str | Path, run_date: date) -> Path:
    """날짜별 고정 파일 경로. 같은 날짜를 다시 실행하면 같은 파일을 교체한다."""
    return Path(report_dir) / f"daily_report_{run_date:%Y%m%d}.pdf"


def write_atomic(path: Path, write: Callable[[Path], None]) -> None:
    """같은 폴더의 임시 파일에 쓴 뒤 os.replace로 교체한다. 실패하면 기존 파일을 그대로 둔다."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    try:
        write(tmp)
        os.replace(tmp, path)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise


def generate_report(
    conn,
    run_date: date,
    report_dir: str | Path,
    font_path: str,
    now: datetime | None = None,
    explain: Callable[[Comparison], Commentary] | None = None,
) -> Path:
    """조회 → 대조 → 기간 비교 → 해설 → PDF 저장까지 한 번에 실행하고 저장한 경로를 돌려준다.

    대조 불일치는 경고 로그만 남기고 PDF는 만든다. 합계 행이 없으면 ReportDataMissing.
    explain이 None이면 해설 없이 만든다. now는 테스트에서 생성 시각을 고정할 때 쓴다.
    """
    order = load_category_order()
    data = load_report_data(conn, run_date, category_order=order)
    checks = build_checks(data)
    comparison = load_comparison(conn, run_date, order)
    if explain is None:
        commentary = Commentary(None, "해설을 요청하지 않았습니다.")
    else:
        commentary = explain(comparison)
    generated_at = now or datetime.now(timezone.utc)

    logger.info(
        "report data: run_date=%s input_articles=%d total_articles=%d company_rows=%d",
        run_date.isoformat(),
        data.input_count,
        data.total.article_count,
        len(data.companies),
    )
    for check in checks:
        if not check.ok:
            logger.warning(
                "check failed: %s (expected=%s, actual=%s)",
                check.label,
                check.expected,
                check.actual,
            )

    logger.info(
        "comparison: yesterday=%s recent_days=%d prior_days=%d commentary=%s",
        "yes" if comparison.yesterday else "missing",
        comparison.recent.days,
        comparison.prior.days,
        "ok" if commentary.text else commentary.reason,
    )

    path = report_path(report_dir, run_date)
    write_atomic(
        path,
        lambda tmp: render_pdf(data, checks, tmp, generated_at, font_path, comparison, commentary),
    )
    logger.info("report saved: %s", path)
    return path


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    """명령줄 인자: --run-date(KST 날짜), --report-dir."""
    parser = argparse.ArgumentParser(description="기업 뉴스 일별 리포트 PDF 생성")
    parser.add_argument(
        "--run-date", type=date.fromisoformat, help="집계 날짜 YYYY-MM-DD (KST). 기본: 전날"
    )
    parser.add_argument("--report-dir", help="저장 폴더. 기본: .env의 REPORT_DIR")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    """명령줄 진입점. 성공 0, 합계 행 없음 · 그 밖의 오류 1 (Airflow 작업 실패로 보이게).

    DB · 설정 모듈은 테스트에서 바꿔 끼우기 쉽게 함수 안에서 import한다.
    """
    from common.config import load_settings
    from common.logging_setup import setup_logging
    from storage.db import get_connection

    args = parse_args(argv)
    settings = load_settings()
    setup_logging(settings.log_level)
    run_date = args.run_date or default_run_date()
    report_dir = args.report_dir or settings.report_dir

    try:
        font_path = resolve_font_path(settings.report_font_path)
        explain = functools.partial(
            generate_commentary,
            api_key=settings.gms_api_key,
            base_url=settings.gms_base_url,
            model=settings.gms_chat_model,
            enabled=settings.report_commentary,
        )
        conn = get_connection()
        try:
            generate_report(conn, run_date, report_dir, font_path, explain=explain)
        finally:
            conn.close()
    except ReportDataMissing as exc:
        logger.error("report skipped: %s (run the Spark job for this date first)", exc)
        return 1
    except Exception:
        logger.exception("report failed: run_date=%s", run_date.isoformat())
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
