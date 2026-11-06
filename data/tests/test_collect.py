"""collector/collect.py 테스트.

실제 API 호출·설정 로딩은 모두 모킹한다 (load_settings, load_companies, naver_news.fetch).
"""

from unittest.mock import patch

import pytest
import requests

from collector.collect import collect
from common.config import Settings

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
