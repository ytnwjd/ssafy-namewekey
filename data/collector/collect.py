"""수집 진입점.

collect(source_name) -> tuple[list[Article], CollectStats]
  1. 원본 데이터 fetch
     - naver_news: 관심 기업마다 검색
       관심 기업 = config/companies.yaml (기본). COMPANY_SOURCE=db면 뉴스 DB company 테이블
       (사용자가 서비스에서 추가한 기업 포함). DB를 못 읽거나 비어 있으면 yaml로 돌아간다
     - rss_*: config/rss_feeds.yaml의 해당 피드를 한 번 받음
  2. clean.py로 정제 (strip_html, normalize_url, parse_datetime)
  3. clean.validate로 검증, 실패 항목은 skipped로 집계하고 계속 진행
  4. company_matcher로 companies 채우기 (정제된 title+summary 기준으로 전체 관심기업과 재매칭)
     - naver_news는 매칭이 없으면 검색어 기업으로 대체
     - rss_*는 검색어가 없으므로 관심 기업이 하나도 언급되지 않은 기사는 저장하지 않음 (irrelevant)
     - config/categories.yaml의 exclude_categories(스포츠)로 분류되는 기사도 저장하지 않음 (irrelevant)
  5. 정규화 URL 기준으로 중복 제거 — 여러 기업 검색에 같은 기사가 걸리면 1건으로 합치고
     companies는 합집합으로 모은다. valid는 중복 제거 후 건수다
     (fetched = valid + skipped + 중복으로 합쳐진 건수 + irrelevant)
  6. Article 리스트 + CollectStats 반환

오류 처리 정책 (F605, 수집 쪽):
- HTTP 요청 timeout=10초, 실패 시 지수 백오프로 최대 3회 재시도 (각 sources 모듈의 fetch에서 처리)
- 그래도 실패하면 해당 기업(네이버) 또는 피드(RSS)만 건너뛰고 CollectStats.errors에 기록
- 항목 단위 실패(url/title 없음 등)는 skipped로 세고 계속 진행
- 한 수집원의 실패가 다른 수집원 수집을 멈추지 않아야 함 (여러 소스를 묶는 main.py가 담당)
- 모든 단계는 logging으로 남김

"""

import argparse
import json
import logging
import os
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path

import requests

from collector import clean
from collector.company_matcher import (
    load_companies,
    load_companies_from_db,
    match_companies,
)
from collector.sources import naver_news, rss
from common.config import load_settings
from common.logging_setup import setup_logging
from common.models import Article, CollectStats
from common.sources import NAVER_NEWS, load_rss_feeds, supported_sources
from consumer.enrich import enrich, is_excluded

logger = logging.getLogger(__name__)


def load_target_companies() -> list[dict]:
    """검색 · 매칭할 관심 기업 목록. COMPANY_SOURCE=db면 뉴스 DB, 아니면 config/companies.yaml."""
    if os.getenv("COMPANY_SOURCE", "yaml").strip().lower() == "db":
        try:
            companies = load_companies_from_db()
        except Exception:
            logger.exception("could not load companies from news DB, falling back to companies.yaml")
        else:
            if companies:
                return companies
            logger.warning("news DB company table is empty, falling back to companies.yaml")
    return load_companies()


def collect(source_name: str) -> tuple[list[Article], CollectStats]:
    """source_name 수집원에서 뉴스를 가져와 정제한다.

    기업(네이버) 또는 피드(RSS) 하나의 fetch가 실패해도 나머지는 계속 진행하고,
    실패 사유는 CollectStats.errors에 쌓인다. source_name이 지원하지 않는 값이면 ValueError.
    """
    sources = supported_sources()
    if source_name not in sources:
        raise ValueError(f"unknown source: {source_name!r} (supported: {sources})")

    companies = load_target_companies()
    started_at = datetime.now(timezone.utc)
    errors: list[str] = []

    if source_name == NAVER_NEWS:
        raw_articles = _fetch_naver(companies, errors)
        keep_unmatched = True
    else:
        raw_articles = _fetch_rss(source_name, errors)
        keep_unmatched = False

    articles, counts = _clean_and_merge(raw_articles, companies, keep_unmatched)

    stats = CollectStats(
        source=source_name,
        started_at=started_at,
        finished_at=datetime.now(timezone.utc),
        fetched=len(raw_articles),
        valid=len(articles),
        skipped=counts["skipped"],
        errors=errors,
    )
    logger.info(
        "collect done: source=%s fetched=%d valid=%d skipped=%d duplicates=%d irrelevant=%d errors=%d",
        source_name,
        stats.fetched,
        stats.valid,
        stats.skipped,
        counts["duplicates"],
        counts["irrelevant"],
        len(errors),
    )
    return articles, stats


def _fetch_naver(companies: list[dict], errors: list[str]) -> list[dict]:
    """기업마다 네이버 뉴스를 검색해 raw 목록을 모은다. 실패한 기업은 errors에 기록하고 건너뛴다."""
    settings = load_settings()
    raw_articles: list[dict] = []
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
        raw_articles.extend(naver_news.to_raw_articles(api_items, company_name))
    return raw_articles


def _fetch_rss(source_name: str, errors: list[str]) -> list[dict]:
    """source_name 피드를 한 번 받아 raw 목록을 반환한다. 실패하면 errors에 기록하고 빈 목록."""
    feed = next(f for f in load_rss_feeds() if f.name == source_name)
    try:
        entries = rss.fetch(feed.url)
    except (requests.RequestException, rss.FeedParseError) as exc:
        message = f"{source_name}: rss fetch failed - {exc}"
        logger.error(message)
        errors.append(message)
        return []
    return rss.to_raw_articles(entries, source_name, feed.publisher)


def _clean_and_merge(
    raw_articles: list[dict], companies: list[dict], keep_unmatched: bool
) -> tuple[list[Article], dict[str, int]]:
    """정제·검증·기업 매칭 후 정규화 URL 기준으로 중복을 합친다.

    keep_unmatched=False면 관심 기업이 하나도 매칭되지 않은 기사는 버리고 irrelevant로 센다.
    exclude_categories(스포츠)로 분류되는 기사도 버리고 irrelevant로 센다.
    """
    counts = {"skipped": 0, "duplicates": 0, "irrelevant": 0}
    articles_by_url: dict[str, Article] = {}

    for raw in raw_articles:
        collected_at = datetime.now(timezone.utc)
        title = clean.strip_html(raw.get("title"))
        summary = clean.strip_html(raw.get("summary"))
        url = clean.normalize_url(raw["url"]) if raw.get("url") else raw.get("url")

        if not clean.validate({"url": url, "title": title}):
            counts["skipped"] += 1
            logger.warning("skip invalid article from %s: %r", raw.get("source"), raw.get("url"))
            continue

        matched_companies = match_companies(title, summary, companies)
        if not matched_companies:
            if not keep_unmatched:
                counts["irrelevant"] += 1
                continue
            matched_companies = raw.get("companies", [])

        category = enrich(title, summary, matched_companies).category
        if is_excluded(category):
            counts["irrelevant"] += 1
            logger.debug("skip %s article: %r", category, title)
            continue

        existing = articles_by_url.get(url)
        if existing is not None:
            counts["duplicates"] += 1
            existing.companies = list(dict.fromkeys([*existing.companies, *matched_companies]))
            continue

        articles_by_url[url] = Article(
            url=url,
            source=raw["source"],
            title=title,
            summary=summary,
            publisher=raw.get("publisher"),
            published_at=clean.parse_datetime(raw.get("published_raw")) or collected_at,
            collected_at=collected_at,
            companies=list(matched_companies),
        )

    return list(articles_by_url.values()), counts


def _main() -> None:
    setup_logging()

    parser = argparse.ArgumentParser(description="뉴스 수집")
    parser.add_argument("--source", required=True, choices=supported_sources())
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
