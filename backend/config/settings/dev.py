"""개발 설정."""

from .base import *

DEBUG = True
SECRET_KEY = env("SECRET_KEY", default="") or "dev-only-secret-key-do-not-use-in-production"
ALLOWED_HOSTS = ["localhost", "127.0.0.1", "[::1]", "backend"]
# Vite 개발 서버를 거친 요청
CSRF_TRUSTED_ORIGINS = ["http://localhost:5173", "http://127.0.0.1:5173"]

SPECTACULAR_SETTINGS["SERVE_PERMISSIONS"] = ["rest_framework.permissions.AllowAny"]
