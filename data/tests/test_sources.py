"""common/sources.py 테스트."""

import pytest

from common.sources import (
    NAVER_NEWS,
    RssFeed,
    load_rss_feeds,
    source_definitions,
    supported_sources,
)


def _write(tmp_path, text: str):
    path = tmp_path / "rss_feeds.yaml"
    path.write_text(text, encoding="utf-8")
    return path


def test_load_rss_feeds(tmp_path):
    path = _write(
        tmp_path,
        """
feeds:
  - name: rss_a
    url: https://a.invalid/rss
    publisher: A신문
  - name: rss_b
    url: https://b.invalid/rss
""",
    )

    assert load_rss_feeds(path) == [
        RssFeed("rss_a", "https://a.invalid/rss", "A신문"),
        RssFeed("rss_b", "https://b.invalid/rss", None),
    ]


def test_missing_file_means_no_rss_sources(tmp_path):
    missing = tmp_path / "none.yaml"
    assert load_rss_feeds(missing) == []
    assert supported_sources(missing) == (NAVER_NEWS,)


@pytest.mark.parametrize(
    "body",
    [
        "feeds:\n  - name: a\n    url: https://a.invalid\n",  # rss_ 접두사 없음
        "feeds:\n  - name: rss_a\n",  # url 없음
        "feeds:\n  - {name: rss_a, url: x}\n  - {name: rss_a, url: y}\n",  # 중복
        "feeds:\n  - just-a-string\n",
    ],
)
def test_invalid_feed_config_raises(tmp_path, body):
    with pytest.raises(ValueError):
        load_rss_feeds(_write(tmp_path, body))


def test_supported_sources_and_definitions(tmp_path):
    path = _write(tmp_path, "feeds:\n  - {name: rss_a, url: 'https://a.invalid/rss'}\n")

    assert supported_sources(path) == (NAVER_NEWS, "rss_a")
    definitions = source_definitions(path)
    assert [d["name"] for d in definitions] == [NAVER_NEWS, "rss_a"]
    assert definitions[1] == {"name": "rss_a", "type": "rss", "base_url": "https://a.invalid/rss"}


def test_project_rss_feeds_yaml_is_valid():
    feeds = load_rss_feeds()
    assert feeds
    assert all(feed.name.startswith("rss_") for feed in feeds)
