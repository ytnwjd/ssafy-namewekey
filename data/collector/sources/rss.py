"""언론사 RSS 피드 수집원.

피드 목록은 config/rss_feeds.yaml (common.sources.load_rss_feeds).

실제 응답에서 확인한 구조 (2026-11-13, 전자신문·ZDNet Korea·연합뉴스 산업):
- entry.link : 언론사 원문 URL (리다이렉트 아님) → 네이버 originallink와 같은 기사면 URL이 같아
  여러 수집원 사이 중복 판별이 된다
- entry.title / entry.summary : 일부 HTML 엔티티(&apos; 등) 포함 → clean.strip_html에서 처리.
  summary가 없는 피드도 있다
- entry.published : RFC 2822, +0900 시간대 포함. 피드에 따라 "+09:00"처럼 표준과 다른 형식도
  있어서, feedparser가 UTC로 정규화한 published_parsed를 우선 사용한다
- 기업명 검색은 지원하지 않는 섹션(카테고리) 피드 → 관심 기업 필터링은 collect.py에서 한다

feedparser에 URL을 직접 넘기면 timeout을 걸 수 없어서, requests로 받은 본문을 파싱한다.
"""

import calendar
import time
from datetime import datetime, timezone

import feedparser
import requests

_TIMEOUT = 10
_MAX_RETRIES = 3
_HEADERS = {"User-Agent": "Mozilla/5.0 (compatible; news-collector/1.0)"}


class FeedParseError(Exception):
    """피드 본문을 RSS/Atom으로 해석할 수 없을 때."""


def fetch(feed_url: str) -> list[dict]:
    """피드를 받아 entry 목록을 반환한다.

    네트워크·HTTP 오류는 지수 백오프(1·2초)로 최대 3회 시도한 뒤 requests.RequestException을
    던진다. 본문이 피드 형식이 아니면 FeedParseError (재시도하지 않음).
    """
    last_error: Exception | None = None
    for attempt in range(_MAX_RETRIES):
        try:
            resp = requests.get(feed_url, headers=_HEADERS, timeout=_TIMEOUT)
            resp.raise_for_status()
            break
        except requests.RequestException as exc:
            last_error = exc
            if attempt < _MAX_RETRIES - 1:
                time.sleep(2**attempt)
    else:
        raise last_error

    parsed = feedparser.parse(resp.content)
    if parsed.bozo and not parsed.entries:
        raise FeedParseError(f"not a valid feed: {feed_url} ({parsed.get('bozo_exception')})")
    return list(parsed.entries)


def _published_raw(entry: dict) -> str | None:
    """발행 시각 문자열. published_parsed(UTC)가 있으면 ISO 8601로, 없으면 원문 그대로."""
    for key in ("published_parsed", "updated_parsed"):
        struct = entry.get(key)
        if struct:
            return datetime.fromtimestamp(calendar.timegm(struct), tz=timezone.utc).isoformat()
    return entry.get("published") or entry.get("updated")


def to_raw_articles(entries: list[dict], source_name: str, publisher: str | None) -> list[dict]:
    """feedparser entry를 collect.py가 처리하는 공통 raw 형식으로 변환한다.

    title/summary/url은 정제 전 원본 그대로 둔다 (clean.py에서 처리).
    검색어 기업이 없으므로 companies는 빈 리스트 — 본문 매칭 결과만 사용한다.
    """
    return [
        {
            "url": entry.get("link"),
            "source": source_name,
            "title": entry.get("title"),
            "summary": entry.get("summary") or None,
            "publisher": publisher,
            "published_raw": _published_raw(entry),
            "companies": [],
        }
        for entry in entries
    ]
