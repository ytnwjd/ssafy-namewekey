"""collector/collect.py 테스트.

실제 API 호출·설정 로딩은 모두 모킹한다 (load_settings, load_companies, naver_news.fetch).
"""

from unittest.mock import patch

import pytest
import requests

from collector.collect import collect, load_target_companies
from common.config import Settings
from common.sources import RssFeed

FAKE_SETTINGS = Settings(
    naver_client_id="id",
    naver_client_secret="secret",
    collect_interval_seconds=600,
    log_level="INFO",
    postgres_host="localhost",
    postgres_port=5432,
    postgres_db=None,
    postgres_user=None,
    postgres_password=None,
)

FAKE_COMPANIES = [
    {"name": "네이버", "aliases": ["NAVER"]},
    {"name": "카카오", "aliases": ["Kakao"]},
]

VALID_ITEM = {
    "title": "<b>네이버</b> 신규 서비스 출시",
    "originallink": "https://example.com/a?utm_source=naver",
    "link": "https://n.news.naver.com/mnews/article/1/1",
    "description": "<b>네이버</b>가 새로운 서비스를 출시했다.",
    "pubDate": "Fri, 06 Nov 2026 15:56:00 +0900",
}

INVALID_ITEM_NO_TITLE = {
    "title": "",
    "originallink": "https://example.com/b",
    "link": "https://example.com/b",
    "description": "제목 없는 기사",
    "pubDate": "Fri, 06 Nov 2026 15:50:00 +0900",
}


@patch("collector.collect.load_companies")
@patch("collector.collect.load_settings")
class TestCollect:
    def test_raises_for_unknown_source(self, mock_settings, mock_companies):
        with pytest.raises(ValueError):
            collect("not_a_real_source")

    @patch("collector.collect.naver_news.fetch")
    def test_builds_articles_from_valid_items(self, mock_fetch, mock_settings, mock_companies):
        mock_settings.return_value = FAKE_SETTINGS
        mock_companies.return_value = [FAKE_COMPANIES[0]]
        mock_fetch.return_value = [VALID_ITEM]

        articles, stats = collect("naver_news")

        assert stats.fetched == 1
        assert stats.valid == 1
        assert stats.skipped == 0
        assert stats.errors == []
        assert len(articles) == 1

        article = articles[0]
        assert article.url == "https://example.com/a"  # utm_source stripped
        assert article.title == "네이버 신규 서비스 출시"  # html stripped
        assert article.companies == ["네이버"]
        assert article.published_at.utcoffset().total_seconds() == 9 * 3600
        assert article.collected_at.tzinfo is not None

    @patch("collector.collect.naver_news.fetch")
    def test_skips_items_missing_title(self, mock_fetch, mock_settings, mock_companies):
        mock_settings.return_value = FAKE_SETTINGS
        mock_companies.return_value = [FAKE_COMPANIES[0]]
        mock_fetch.return_value = [INVALID_ITEM_NO_TITLE]

        articles, stats = collect("naver_news")

        assert stats.fetched == 1
        assert stats.valid == 0
        assert stats.skipped == 1
        assert articles == []

    @patch("collector.collect.naver_news.fetch")
    def test_one_company_failure_does_not_stop_others(self, mock_fetch, mock_settings, mock_companies):
        mock_settings.return_value = FAKE_SETTINGS
        mock_companies.return_value = FAKE_COMPANIES  # 네이버, 카카오

        def fetch_side_effect(client_id, client_secret, query, display=20):
            if query == "네이버":
                raise requests.ConnectionError("network down")
            return [VALID_ITEM]

        mock_fetch.side_effect = fetch_side_effect

        articles, stats = collect("naver_news")

        assert len(stats.errors) == 1
        assert "네이버" in stats.errors[0]
        assert stats.fetched == 1  # 카카오분만 집계됨
        assert stats.valid == 1
        assert len(articles) == 1


@patch("collector.collect.naver_news.fetch")
@patch("collector.collect.load_companies")
@patch("collector.collect.load_settings")
def test_same_url_from_multiple_company_searches_is_merged(mock_settings, mock_companies, mock_fetch):
    """네이버·카카오 검색 양쪽에 같은 기사가 걸리면 1건으로 합치고 기업을 모두 남긴다."""
    mock_settings.return_value = FAKE_SETTINGS
    mock_companies.return_value = FAKE_COMPANIES  # 네이버, 카카오
    both = {
        **VALID_ITEM,
        "title": "<b>네이버</b>·<b>카카오</b> 협업 발표",
        "description": "두 회사가 협업한다.",
        # 같은 기사, 추적 파라미터만 다름 -> 정규화 후 같은 URL
        "originallink": "https://example.com/both?utm_source=naver",
    }
    second_copy = {**both, "originallink": "https://example.com/both?utm_campaign=x"}

    def fetch_side_effect(client_id, client_secret, query, display=20):
        return [both] if query == "네이버" else [second_copy]

    mock_fetch.side_effect = fetch_side_effect

    articles, stats = collect("naver_news")

    assert len(articles) == 1
    assert articles[0].url == "https://example.com/both"
    assert articles[0].companies == ["네이버", "카카오"]
    assert (stats.fetched, stats.valid, stats.skipped) == (2, 1, 0)


@patch("collector.collect.naver_news.fetch")
@patch("collector.collect.load_companies")
@patch("collector.collect.load_settings")
def test_duplicate_merges_fallback_company_of_each_search(mock_settings, mock_companies, mock_fetch):
    """본문에 기업명이 없어 검색어 기업으로 대체된 경우에도 두 검색어 기업이 모두 남는다."""
    mock_settings.return_value = FAKE_SETTINGS
    mock_companies.return_value = FAKE_COMPANIES
    no_mention = {**VALID_ITEM, "title": "IT 업계 동향", "description": "업계 소식"}
    mock_fetch.return_value = [no_mention]

    articles, stats = collect("naver_news")

    assert len(articles) == 1
    assert articles[0].companies == ["네이버", "카카오"]
    assert (stats.fetched, stats.valid) == (2, 1)


# ── RSS 수집원 ─────────────────────────────────────────────

RSS_FEED = RssFeed("rss_test", "https://feed.invalid/rss", "테스트신문")


def _rss_entry(title, link, summary="요약"):
    return {"title": title, "link": link, "summary": summary, "published": "Fri, 13 Nov 2026 10:00:00 +0900"}


@pytest.fixture
def rss_env():
    with (
        patch("collector.collect.supported_sources", return_value=("naver_news", "rss_test")),
        patch("collector.collect.load_rss_feeds", return_value=[RSS_FEED]),
        patch("collector.collect.load_companies", return_value=FAKE_COMPANIES),
        patch("collector.collect.rss.fetch") as mock_fetch,
    ):
        yield mock_fetch


def test_rss_keeps_only_articles_mentioning_companies(rss_env):
    rss_env.return_value = [
        _rss_entry("네이버 신규 서비스", "https://example.com/1"),
        _rss_entry("날씨 소식", "https://example.com/2"),  # 관심 기업 없음
        _rss_entry("", "https://example.com/3"),  # 제목 없음
    ]

    articles, stats = collect("rss_test")

    assert [a.url for a in articles] == ["https://example.com/1"]
    assert articles[0].companies == ["네이버"]
    assert articles[0].source == "rss_test"
    assert articles[0].publisher == "테스트신문"
    # 관심 기업이 없는 기사는 skipped(검증 실패)가 아니라 저장 대상에서 빠진 것
    assert (stats.fetched, stats.valid, stats.skipped) == (3, 1, 1)
    assert stats.errors == []


def test_sports_articles_are_dropped_as_irrelevant(rss_env):
    rss_env.return_value = [
        _rss_entry("네이버 신규 서비스", "https://example.com/1"),
        _rss_entry("네이버 후원 프로농구 경기, 삼성 5연승", "https://example.com/2"),  # 스포츠
    ]

    articles, stats = collect("rss_test")

    assert [a.url for a in articles] == ["https://example.com/1"]
    assert (stats.fetched, stats.valid, stats.skipped) == (2, 1, 0)


def test_rss_fetch_failure_is_recorded(rss_env):
    rss_env.side_effect = requests.ConnectionError("down")

    articles, stats = collect("rss_test")

    assert articles == []
    assert stats.fetched == 0
    assert "rss_test" in stats.errors[0]


def test_rss_parse_failure_is_recorded(rss_env):
    from collector.sources.rss import FeedParseError

    rss_env.side_effect = FeedParseError("not a valid feed")

    articles, stats = collect("rss_test")

    assert articles == []
    assert "not a valid feed" in stats.errors[0]


def test_rss_source_does_not_call_naver(rss_env):
    rss_env.return_value = []
    with patch("collector.collect.naver_news.fetch") as naver_fetch:
        collect("rss_test")
    naver_fetch.assert_not_called()


# ── 관심 기업 목록 (COMPANY_SOURCE) ─────────────────────

YAML_COMPANIES = [{"name": "네이버", "aliases": []}]
DB_COMPANIES = [{"name": "네이버", "aliases": []}, {"name": "우리가추가한회사", "aliases": []}]


@pytest.mark.parametrize("value", [None, "", "yaml"])
def test_target_companies_default_to_yaml(monkeypatch, value):
    if value is None:
        monkeypatch.delenv("COMPANY_SOURCE", raising=False)
    else:
        monkeypatch.setenv("COMPANY_SOURCE", value)

    with (
        patch("collector.collect.load_companies", return_value=YAML_COMPANIES),
        patch("collector.collect.load_companies_from_db") as from_db,
    ):
        assert load_target_companies() == YAML_COMPANIES
    from_db.assert_not_called()


def test_target_companies_from_news_db_include_user_added(monkeypatch):
    monkeypatch.setenv("COMPANY_SOURCE", "db")

    with patch("collector.collect.load_companies_from_db", return_value=DB_COMPANIES):
        assert load_target_companies() == DB_COMPANIES


@pytest.mark.parametrize("db_result", [RuntimeError("db down"), []])
def test_target_companies_fall_back_to_yaml_when_db_fails_or_is_empty(monkeypatch, db_result):
    monkeypatch.setenv("COMPANY_SOURCE", "db")
    side_effect = db_result if isinstance(db_result, Exception) else None

    with (
        patch(
            "collector.collect.load_companies_from_db",
            side_effect=side_effect,
            return_value=db_result,
        ),
        patch("collector.collect.load_companies", return_value=YAML_COMPANIES),
    ):
        assert load_target_companies() == YAML_COMPANIES


def test_naver_searches_user_added_company_from_news_db(monkeypatch):
    monkeypatch.setenv("COMPANY_SOURCE", "db")
    queries = []

    def fetch(client_id, client_secret, query, display=20):
        queries.append(query)
        return []

    with (
        patch("collector.collect.load_settings", return_value=FAKE_SETTINGS),
        patch("collector.collect.load_companies_from_db", return_value=DB_COMPANIES),
        patch("collector.collect.naver_news.fetch", side_effect=fetch),
    ):
        collect("naver_news")

    assert queries == ["네이버", "우리가추가한회사"]
