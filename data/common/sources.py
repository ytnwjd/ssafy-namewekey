"""수집원 목록 — 수집(collector)과 사전 데이터(storage.seed)가 함께 참조한다.

- naver_news: NAVER API HUB 뉴스 검색
- rss_*: config/rss_feeds.yaml에 등록된 피드
"""

from dataclasses import dataclass
from pathlib import Path

import yaml

NAVER_NEWS = "naver_news"
NAVER_NEWS_BASE_URL = "https://naverapihub.apigw.ntruss.com/search/v1/news"
RSS_FEEDS_PATH = "config/rss_feeds.yaml"


@dataclass(frozen=True)
class RssFeed:
    name: str
    url: str
    publisher: str | None = None


def load_rss_feeds(path: str | Path = RSS_FEEDS_PATH) -> list[RssFeed]:
    """rss_feeds.yaml을 읽어 RssFeed 목록을 반환한다. 파일이 없으면 빈 목록.

    name이 비었거나 rss_로 시작하지 않거나 중복이면, url이 비었으면 ValueError.
    """
    path = Path(path)
    if not path.exists():
        return []
    with path.open(encoding="utf-8") as f:
        data = yaml.safe_load(f) or {}

    feeds: list[RssFeed] = []
    seen: set[str] = set()
    for index, item in enumerate(data.get("feeds") or []):
        if not isinstance(item, dict):
            raise ValueError(f"feeds[{index}]: must be a mapping")
        name = (item.get("name") or "").strip()
        url = (item.get("url") or "").strip()
        if not name.startswith("rss_"):
            raise ValueError(f"feeds[{index}]: name must start with 'rss_' (got {name!r})")
        if name in seen:
            raise ValueError(f"feeds[{index}]: duplicate name {name!r}")
        if not url:
            raise ValueError(f"feeds[{index}] ({name}): url is required")
        seen.add(name)
        feeds.append(RssFeed(name=name, url=url, publisher=(item.get("publisher") or None)))
    return feeds


def supported_sources(path: str | Path = RSS_FEEDS_PATH) -> tuple[str, ...]:
    """실행 가능한 수집원 이름 목록. naver_news가 항상 먼저 온다."""
    return (NAVER_NEWS, *(feed.name for feed in load_rss_feeds(path)))


def source_definitions(path: str | Path = RSS_FEEDS_PATH) -> list[dict]:
    """news_source 테이블에 등록할 {name, type, base_url} 목록."""
    return [
        {"name": NAVER_NEWS, "type": "api", "base_url": NAVER_NEWS_BASE_URL},
        *({"name": f.name, "type": "rss", "base_url": f.url} for f in load_rss_feeds(path)),
    ]
