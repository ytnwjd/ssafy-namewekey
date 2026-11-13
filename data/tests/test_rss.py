"""collector/sources/rss.py 테스트. 네트워크는 모두 가짜로 바꾼다.

샘플 XML은 실제 피드(전자신문·ZDNet Korea·연합뉴스)에서 확인한 구조를 따른다.
"""

from datetime import datetime, timezone
from unittest.mock import Mock, patch

import pytest
import requests

from collector import clean
from collector.sources import rss

SAMPLE_RSS = """<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0">
<channel>
  <title>테스트 피드</title>
  <item>
    <title>삼성전자, &apos;AI 반도체&apos; 투자 확대</title>
    <link>https://www.example.com/news/1?utm_source=rss</link>
    <description><![CDATA[<p>삼성전자가 <b>투자</b>를 늘린다.</p>]]></description>
    <pubDate>Fri, 13 Nov 2026 10:26:48 +0900</pubDate>
  </item>
  <item>
    <title>요약 없는 기사</title>
    <link>https://www.example.com/news/2</link>
    <pubDate>Fri, 13 Nov 2026 10:33:45 +09:00</pubDate>
  </item>
  <item>
    <title>날짜 없는 기사</title>
    <link>https://www.example.com/news/3</link>
  </item>
</channel>
</rss>
""".encode("utf-8")


def _response(content: bytes = SAMPLE_RSS, status: int = 200) -> Mock:
    resp = Mock()
    resp.content = content
    resp.status_code = status
    if status >= 400:
        resp.raise_for_status.side_effect = requests.HTTPError(f"{status} error")
    else:
        resp.raise_for_status.return_value = None
    return resp


# ── fetch ──────────────────────────────────────────────────


@patch("collector.sources.rss.requests.get")
def test_fetch_returns_entries_with_timeout(mock_get):
    mock_get.return_value = _response()

    entries = rss.fetch("https://feed.invalid/rss")

    assert len(entries) == 3
    assert mock_get.call_args.kwargs["timeout"] == 10


@patch("collector.sources.rss.time.sleep")
@patch("collector.sources.rss.requests.get")
def test_fetch_retries_then_succeeds(mock_get, mock_sleep):
    mock_get.side_effect = [requests.ConnectionError("down"), _response()]

    entries = rss.fetch("https://feed.invalid/rss")

    assert len(entries) == 3
    assert mock_get.call_count == 2
    mock_sleep.assert_called_once_with(1)


@patch("collector.sources.rss.time.sleep")
@patch("collector.sources.rss.requests.get")
def test_fetch_raises_after_three_attempts(mock_get, mock_sleep):
    mock_get.return_value = _response(status=503)

    with pytest.raises(requests.HTTPError):
        rss.fetch("https://feed.invalid/rss")

    assert mock_get.call_count == 3
    assert [c.args[0] for c in mock_sleep.call_args_list] == [1, 2]


@patch("collector.sources.rss.requests.get")
def test_fetch_raises_parse_error_for_non_feed(mock_get):
    mock_get.return_value = _response(b"<html><body>not a feed</body></html><<<")

    with pytest.raises(rss.FeedParseError):
        rss.fetch("https://feed.invalid/rss")

    assert mock_get.call_count == 1  # 형식 오류는 재시도하지 않음


# ── to_raw_articles ────────────────────────────────────────


@pytest.fixture
def raw_articles():
    with patch("collector.sources.rss.requests.get", return_value=_response()):
        entries = rss.fetch("https://feed.invalid/rss")
    return rss.to_raw_articles(entries, "rss_test", "테스트신문")


def test_to_raw_articles_maps_fields(raw_articles):
    first = raw_articles[0]
    assert first["url"] == "https://www.example.com/news/1?utm_source=rss"  # 정규화는 clean.py에서
    assert first["source"] == "rss_test"
    assert first["publisher"] == "테스트신문"
    assert first["companies"] == []
    assert "<b>" in first["summary"]  # HTML 제거는 clean.py에서


def test_published_raw_is_utc_iso_and_parses_to_same_instant(raw_articles):
    published = clean.parse_datetime(raw_articles[0]["published_raw"])
    assert published == datetime(2026, 11, 13, 1, 26, 48, tzinfo=timezone.utc)


def test_nonstandard_timezone_format_is_still_parsed(raw_articles):
    # "+09:00" 형식은 RFC 2822 파서로는 실패하지만 published_parsed로 처리된다
    published = clean.parse_datetime(raw_articles[1]["published_raw"])
    assert published == datetime(2026, 11, 13, 1, 33, 45, tzinfo=timezone.utc)


def test_missing_summary_and_date_become_none(raw_articles):
    assert raw_articles[1]["summary"] is None
    assert raw_articles[2]["published_raw"] is None


def test_cleaned_values(raw_articles):
    first = raw_articles[0]
    assert clean.strip_html(first["title"]) == "삼성전자, 'AI 반도체' 투자 확대"
    assert clean.strip_html(first["summary"]) == "삼성전자가 투자를 늘린다."
    assert clean.normalize_url(first["url"]) == "https://www.example.com/news/1"
