"""WSGI 진입점. 기본 실행은 ASGI(Daphne)를 쓴다."""

import os

from django.core.wsgi import get_wsgi_application

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings.prod")

application = get_wsgi_application()
