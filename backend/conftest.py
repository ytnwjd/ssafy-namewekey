"""pytest 공통 설정."""

import pytest


@pytest.fixture(autouse=True)
def _test_settings(settings):
    """Redis 없이 돌고, 비밀번호 해시가 테스트를 느리게 하지 않게 한다."""
    settings.CHANNEL_LAYERS = {"default": {"BACKEND": "channels.layers.InMemoryChannelLayer"}}
    settings.PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]
