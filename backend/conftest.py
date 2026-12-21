"""pytest 공통 설정."""

import pytest
from django.core.cache import cache


@pytest.fixture(autouse=True)
def _test_settings(settings):
    """Redis 없이 돌고, 비밀번호 해시가 테스트를 느리게 하지 않게 한다."""
    settings.CHANNEL_LAYERS = {"default": {"BACKEND": "channels.layers.InMemoryChannelLayer"}}
    settings.CACHES = {"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}}
    cache.clear()
    settings.PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]
    # .env에 ES 주소가 있어도 테스트는 실제 ES에 쓰지 않는다
    # (검색 테스트는 가짜 클라이언트를 끼운다)
    settings.ELASTICSEARCH_URL = ""
