"""collector/sources/naver_news.py 테스트.

fetch()는 requests.get을 모킹해 네트워크 호출 없이 재시도/실패 동작을 검증한다.
to_raw_articles()는 실제 API 응답 샘플(2026-11-06 실제 호출로 확보)을 고정값으로 써서 검증한다.
"""

from unittest.mock import MagicMock, patch

import pytest
import requests

from collector.sources.naver_news import fetch, to_raw_articles

# 2026-11-06 실제 호출로 확인한 NAVER API HUB 응답 item 형태
SAMPLE_ITEM_WITH_REDIRECT = {
    "title": "<b>삼성전자</b> 주가 급락",
    "originallink": "https://www.mk.co.kr/article/12200509",
    "link": "https://n.news.naver.com/mnews/article/024/0000109440?sid=101",
    "description": "지난 한 달간 개인투자자가 9조원 넘게 순매수한 <b>삼성전자</b>가 급락했다.",
    "pubDate": "Fri, 06 Nov 2026 15:56:00 +0900",
}

SAMPLE_ITEM_NO_REDIRECT = {
    "title": "코스피, 6%대 급락",
    "originallink": "http://www.iminju.net/news/articleView.html?idxno=172089",
    "link": "http://www.iminju.net/news/articleView.html?idxno=172089",
    "description": "이날 <b>삼성전자</b>는 전 거래일 대비 6.35% 하락했다.",
    "pubDate": "Fri, 06 Nov 2026 15:54:00 +0900",
}

SAMPLE_ITEM_NO_ORIGINALLINK = {
    "title": "원문 링크 없는 기사",
    "originallink": "",
    "link": "https://n.news.naver.com/mnews/article/999/0000000000",
    "description": "originallink가 빈 문자열인 경우",
    "pubDate": "Fri, 06 Nov 2026 15:50:00 +0900",
}


class TestToRawArticles:
    def test_prefers_originallink_when_different_from_link(self):
        raw = to_raw_articles([SAMPLE_ITEM_WITH_REDIRECT], "삼성전자")
        assert raw[0]["url"] == "https://www.mk.co.kr/article/12200509"

    def test_uses_originallink_when_same_as_link(self):
        raw = to_raw_articles([SAMPLE_ITEM_NO_REDIRECT], "삼성전자")
        assert raw[0]["url"] == "http://www.iminju.net/news/articleView.html?idxno=172089"

    def test_falls_back_to_link_when_originallink_empty(self):
        raw = to_raw_articles([SAMPLE_ITEM_NO_ORIGINALLINK], "테스트기업")
        assert raw[0]["url"] == "https://n.news.naver.com/mnews/article/999/0000000000"

    def test_keeps_raw_html_untouched(self):
        """strip_html은 clean.py 책임이므로 여기서는 원본 그대로 남아야 한다."""
        raw = to_raw_articles([SAMPLE_ITEM_WITH_REDIRECT], "삼성전자")
        assert raw[0]["title"] == "<b>삼성전자</b> 주가 급락"

    def test_publisher_is_none_since_api_has_no_such_field(self):
        raw = to_raw_articles([SAMPLE_ITEM_WITH_REDIRECT], "삼성전자")
        assert raw[0]["publisher"] is None

    def test_sets_source_and_companies(self):
        raw = to_raw_articles([SAMPLE_ITEM_WITH_REDIRECT], "삼성전자")
        assert raw[0]["source"] == "naver_news"
        assert raw[0]["companies"] == ["삼성전자"]

    def test_empty_items_returns_empty_list(self):
        assert to_raw_articles([], "삼성전자") == []


class TestFetch:
    def _mock_response(self, status_ok=True, items=None):
        resp = MagicMock()
        if status_ok:
            resp.raise_for_status.return_value = None
            resp.json.return_value = {"items": items or []}
        else:
            resp.raise_for_status.side_effect = requests.HTTPError("boom")
        return resp

    @patch("collector.sources.naver_news.requests.get")
    def test_returns_items_on_success(self, mock_get):
        mock_get.return_value = self._mock_response(items=[SAMPLE_ITEM_WITH_REDIRECT])

        items = fetch("id", "secret", "삼성전자")

        assert items == [SAMPLE_ITEM_WITH_REDIRECT]
        mock_get.assert_called_once()
        called_headers = mock_get.call_args.kwargs["headers"]
        assert called_headers["X-NCP-APIGW-API-KEY-ID"] == "id"
        assert called_headers["X-NCP-APIGW-API-KEY"] == "secret"

    @patch("collector.sources.naver_news.time.sleep")
    @patch("collector.sources.naver_news.requests.get")
    def test_retries_then_succeeds(self, mock_get, mock_sleep):
        mock_get.side_effect = [
            requests.ConnectionError("network down"),
            requests.ConnectionError("network down"),
            self._mock_response(items=[SAMPLE_ITEM_WITH_REDIRECT]),
        ]

        items = fetch("id", "secret", "삼성전자")

        assert items == [SAMPLE_ITEM_WITH_REDIRECT]
        assert mock_get.call_count == 3
        assert mock_sleep.call_count == 2  # 재시도 사이에만 대기

    @patch("collector.sources.naver_news.time.sleep")
    @patch("collector.sources.naver_news.requests.get")
    def test_raises_after_max_retries(self, mock_get, mock_sleep):
        mock_get.side_effect = requests.ConnectionError("network down")

        with pytest.raises(requests.ConnectionError):
            fetch("id", "secret", "삼성전자")

        assert mock_get.call_count == 3
