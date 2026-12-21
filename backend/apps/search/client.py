"""Elasticsearch 연결. ELASTICSEARCH_URL이 비어 있으면 검색을 끈다."""

from functools import lru_cache

from django.conf import settings


class SearchUnavailable(Exception):
    """ES 주소가 없거나 ES가 응답하지 않는다."""


def is_enabled():
    """ES 주소가 설정돼 있는지."""
    return bool(settings.ELASTICSEARCH_URL)


def get_client():
    """설정된 ES 클라이언트. 주소가 없으면 SearchUnavailable."""
    if not is_enabled():
        raise SearchUnavailable("ELASTICSEARCH_URL이 비어 있어요.")
    return _client(settings.ELASTICSEARCH_URL, settings.ELASTICSEARCH_TIMEOUT)


@lru_cache(maxsize=4)
def _client(url, timeout):
    """주소 · 타임아웃마다 클라이언트 하나를 재사용한다 (연결 풀을 같이 쓴다)."""
    from elasticsearch import Elasticsearch

    return Elasticsearch(url, request_timeout=timeout, max_retries=1, retry_on_timeout=False)
