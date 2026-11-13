"""수집 진입점.

collect(source_name) -> tuple[list[Article], CollectStats]
  1. config/companies.yaml의 기업마다 sources/{source_name}에서 원본 데이터 fetch
  2. clean.py로 정제 (strip_html, normalize_url, parse_datetime)
  3. clean.validate로 검증, 실패 항목은 skipped로 집계하고 계속 진행
  4. company_matcher로 companies 채우기 (정제된 title+summary 기준으로 전체 관심기업과 재매칭)
  5. 정규화 URL 기준으로 중복 제거 — 여러 기업 검색에 같은 기사가 걸리면 1건으로 합치고
     companies는 합집합으로 모은다. valid는 중복 제거 후 건수다
     (fetched - skipped - valid = 중복으로 합쳐진 건수)
  6. Article 리스트 + CollectStats 반환

오류 처리 정책 (F605, 수집 쪽):
- HTTP 요청 timeout=10초, 실패 시 지수 백오프로 최대 3회 재시도 (sources/naver_news.fetch에서 처리)
- 그래도 실패하면 해당 기업만 건너뛰고 CollectStats.errors에 기록, 다른 기업은 계속 진행
- 항목 단위 실패(url/title 없음 등)는 skipped로 세고 계속 진행
- 한 수집원의 실패가 다른 수집원 수집을 멈추지 않아야 함 (여러 소스를 묶는 main.py가 담당)
- 모든 단계는 logging으로 남김

"""

import argparse
import json
import logging
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path

import requests

from collector import clean
from collector.company_matcher import load_companies, match_companies
from collector.sources import naver_news
from common.config import load_settings
from common.logging_setup import setup_logging
from common.models import Article, CollectStats

logger = logging.getLogger(__name__)

_SUPPORTED_SOURCES = ("naver_news",)


def collect(source_name: str) -> tuple[list[Article], CollectStats]:
    """config/companies.yaml의 기업마다 source_name 수집원에서 뉴스를 가져와 정제한다.

    기업 하나의 fetch가 실패해도 다른 기업은 계속 진행하고, 실패 사유는
    CollectStats.errors에 쌓인다. source_name이 지원하지 않는 값이면 ValueError.
    """
    if source_name not in _SUPPORTED_SOURCES:
        raise ValueError(f"unknown source: {source_name!r} (supported: {_SUPPORTED_SOURCES})")

    settings = load_settings()
    companies = load_companies()

    started_at = datetime.now(timezone.utc)
    fetched = 0
    skipped = 0
    duplicates = 0
    errors: list[str] = []
    articles_by_url: dict[str, Article] = {}

    for company in companies:
        company_name = company["name"]
        try:
            api_items = naver_news.fetch(
                settings.naver_client_id, settings.naver_client_secret, company_name
            )
        except requests.RequestException as exc:
            message = f"{company_name}: naver_news fetch failed - {exc}"
            logger.error(message)
            errors.append(message)
            continue

        raw_articles = naver_news.to_raw_articles(api_items, company_name)
        fetched += len(raw_articles)

        for raw in raw_articles:
            collected_at = datetime.now(timezone.utc)
            title = clean.strip_html(raw.get("title"))
            summary = clean.strip_html(raw.get("summary"))
            url = clean.normalize_url(raw["url"]) if raw.get("url") else raw.get("url")

            if not clean.validate({"url": url, "title": title}):
                skipped += 1
                logger.warning("skip invalid article from %s: %r", company_name, raw.get("url"))
                continue

            published_at = clean.parse_datetime(raw.get("published_raw")) or collected_at
            matched_companies = match_companies(title, summary, companies) or raw.get("companies", [])

            existing = articles_by_url.get(url)
            if existing is not None:
                duplicates += 1
                existing.companies = list(dict.fromkeys([*existing.companies, *matched_companies]))
                continue

            articles_by_url[url] = Article(
                url=url,
                source=raw["source"],
                title=title,
                summary=summary,
                publisher=raw.get("publisher"),
                published_at=published_at,
                collected_at=collected_at,
                companies=list(matched_companies),
            )

    articles = list(articles_by_url.values())
    valid = len(articles)
    finished_at = datetime.now(timezone.utc)
    stats = CollectStats(
        source=source_name,
        started_at=started_at,
        finished_at=finished_at,
        fetched=fetched,
        valid=valid,
        skipped=skipped,
        errors=errors,
    )
    logger.info(
        "collect done: source=%s fetched=%d valid=%d skipped=%d duplicates=%d errors=%d",
        source_name,
        fetched,
        valid,
        skipped,
        duplicates,
        len(errors),
    )
    return articles, stats


def _main() -> None:
    setup_logging()

    parser = argparse.ArgumentParser(description="뉴스 수집")
    parser.add_argument("--source", required=True, choices=_SUPPORTED_SOURCES)
    parser.add_argument("--dry-run", action="store_true", help="output/ 에 JSON으로 저장")
    args = parser.parse_args()

    articles, stats = collect(args.source)

    print(
        f"source={stats.source} fetched={stats.fetched} valid={stats.valid} "
        f"skipped={stats.skipped} errors={len(stats.errors)}"
    )
    for error in stats.errors:
        print(f"  - {error}")

    if args.dry_run:
        output_dir = Path("output")
        output_dir.mkdir(parents=True, exist_ok=True)
        timestamp = stats.started_at.strftime("%Y%m%dT%H%M%SZ")
        out_path = output_dir / f"{args.source}_{timestamp}.json"
        with out_path.open("w", encoding="utf-8") as f:
            json.dump([asdict(a) for a in articles], f, ensure_ascii=False, indent=2, default=str)
        print(f"wrote {len(articles)} articles to {out_path}")


if __name__ == "__main__":
    _main()
