"""운영 설정. 필수 환경 변수가 없으면 시작하지 않는다."""

from django.core.exceptions import ImproperlyConfigured

from .base import *


def _require(name):
    """필수 환경 변수를 읽는다. 비어 있으면 시작하지 않는다."""
    value = env(name, default="")
    if not value:
        raise ImproperlyConfigured(f"운영 환경 변수 {name}이(가) 비어 있습니다.")
    return value


DEBUG = False

SECRET_KEY = _require("SECRET_KEY")
if len(SECRET_KEY) < 32:
    raise ImproperlyConfigured("SECRET_KEY는 32자 이상이어야 합니다 (JWT 서명에도 사용).")

_require("POSTGRES_PASSWORD")
_require("ALLOWED_HOSTS")
ALLOWED_HOSTS = env.list("ALLOWED_HOSTS")
CSRF_TRUSTED_ORIGINS = env.list("CSRF_TRUSTED_ORIGINS", default=[])

# HTTPS는 nginx가 처리하고 X-Forwarded-Proto로 알려 준다
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")

# 쿠키는 HTTPS로만 보낸다. 로컬에서 http로 compose를 확인할 때만 COOKIE_SECURE=false
COOKIE_SECURE = env.bool("COOKIE_SECURE", default=True)
SESSION_COOKIE_SECURE = COOKIE_SECURE
CSRF_COOKIE_SECURE = COOKIE_SECURE
REFRESH_COOKIE_SECURE = COOKIE_SECURE

# 프로세스가 여러 개여도 로그인 실패 횟수를 같이 센다 (개발은 기본값인 메모리)
CACHES = {
    "default": {
        "BACKEND": "django.core.cache.backends.redis.RedisCache",
        "LOCATION": REDIS_URL,
        "KEY_PREFIX": "wekey",
    }
}

# API 문서는 Django admin에 로그인한 관리자만 본다
SPECTACULAR_SETTINGS["SERVE_PERMISSIONS"] = ["rest_framework.permissions.IsAdminUser"]
SPECTACULAR_SETTINGS["SERVE_AUTHENTICATION"] = [
    "rest_framework.authentication.SessionAuthentication"
]
