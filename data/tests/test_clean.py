"""collector/clean.py 순수 함수 테스트."""

from datetime import timezone

from collector.clean import normalize_url, parse_datetime, strip_html, validate


class TestStripHtml:
    def test_removes_tags_and_restores_entities(self):
        assert strip_html("<b>삼성전자</b> 주가 &quot;급락&quot;") == '삼성전자 주가 "급락"'

    def test_collapses_whitespace(self):
        assert strip_html("hello\n\n  world  ") == "hello world"

    def test_none_passes_through(self):
        assert strip_html(None) is None

    def test_empty_string(self):
        assert strip_html("") == ""


class TestParseDatetime:
    def test_rfc2822_with_offset_is_timezone_aware(self):
        dt = parse_datetime("Fri, 06 Nov 2026 15:56:00 +0900")
        assert dt is not None
        assert dt.tzinfo is not None
        assert dt.utcoffset().total_seconds() == 9 * 3600
        assert dt.year == 2026 and dt.month == 11 and dt.day == 6

    def test_iso8601_with_offset(self):
        dt = parse_datetime("2026-11-06T15:56:00+09:00")
        assert dt is not None
        assert dt.utcoffset().total_seconds() == 9 * 3600

    def test_iso8601_with_z_suffix_is_utc(self):
        dt = parse_datetime("2026-11-06T06:56:00Z")
        assert dt is not None
        assert dt.utcoffset() == timezone.utc.utcoffset(None)

    def test_missing_timezone_assumes_kst(self):
        dt = parse_datetime("2026-11-06T15:56:00")
        assert dt is not None
        assert dt.utcoffset().total_seconds() == 9 * 3600

    def test_unparseable_returns_none(self):
        assert parse_datetime("not a date") is None

    def test_none_returns_none(self):
        assert parse_datetime(None) is None

    def test_empty_string_returns_none(self):
        assert parse_datetime("") is None


class TestNormalizeUrl:
    def test_strips_utm_params(self):
        url = "https://example.com/a?utm_source=naver&utm_medium=news&id=1"
        assert normalize_url(url) == "https://example.com/a?id=1"

    def test_lowercases_host(self):
        assert normalize_url("https://EXAMPLE.com/a") == "https://example.com/a"

    def test_removes_trailing_slash(self):
        assert normalize_url("https://example.com/a/") == "https://example.com/a"

    def test_keeps_root_slash(self):
        assert normalize_url("https://example.com/") == "https://example.com/"

    def test_removes_fragment(self):
        assert normalize_url("https://example.com/a#section") == "https://example.com/a"

    def test_keeps_non_tracking_query_params(self):
        assert normalize_url("https://example.com/a?id=1&page=2") == "https://example.com/a?id=1&page=2"

    def test_no_query_params_untouched(self):
        assert normalize_url("https://example.com/a") == "https://example.com/a"


class TestValidate:
    def test_valid_when_url_and_title_present(self):
        assert validate({"url": "https://example.com", "title": "제목"}) is True

    def test_invalid_when_url_missing(self):
        assert validate({"title": "제목"}) is False

    def test_invalid_when_title_missing(self):
        assert validate({"url": "https://example.com"}) is False

    def test_invalid_when_url_empty_string(self):
        assert validate({"url": "", "title": "제목"}) is False

    def test_invalid_when_both_missing(self):
        assert validate({}) is False
