"""운영 설정 검사. 개발 설정과 섞이지 않게 새 프로세스에서 불러온다.

pytest는 개발 설정(config.settings.dev)으로 이미 Django를 띄운 상태라
같은 프로세스에서는 운영 설정을 다시 불러올 수 없다.
"""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

# manage.py가 있는 backend/ (config 패키지를 찾을 수 있는 위치)
BACKEND_DIR = Path(__file__).resolve().parents[3]

# 새 프로세스에서 실행할 코드: 쿠키 보안 값 세 개를 JSON으로 출력한다
# 순서: SESSION_COOKIE_SECURE, CSRF_COOKIE_SECURE, REFRESH_COOKIE_SECURE
PRINT_SETTINGS = (
    "import json; from django.conf import settings as s; "
    "print(json.dumps([s.SESSION_COOKIE_SECURE, s.CSRF_COOKIE_SECURE, s.REFRESH_COOKIE_SECURE]))"
)


def load_prod_settings(**overrides):
    """운영 설정을 새 프로세스에서 불러와 쿠키 보안 값을 돌려준다."""
    # 내 터미널에 COOKIE_SECURE가 있어도 기본값을 검사하도록 뺀다
    env = {key: value for key, value in os.environ.items() if key != "COOKIE_SECURE"}

    # 운영 설정이 시작하려면 꼭 필요한 값. 테스트용 가짜 값이고, overrides로 바꿔 넣는다
    env.update(
        {
            "DJANGO_SETTINGS_MODULE": "config.settings.prod",
            "SECRET_KEY": "x" * 40,
            "POSTGRES_PASSWORD": "test",
            "ALLOWED_HOSTS": "localhost",
            **overrides,
        }
    )

    # 실패해도 예외를 던지지 않고 종료 코드 · 에러 출력을 돌려준다 (check=False)
    result = subprocess.run(
        [sys.executable, "-c", f"import django; django.setup(); {PRINT_SETTINGS}"],
        cwd=BACKEND_DIR,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )

    return result


# COOKIE_SECURE를 안 넣으면 운영은 쿠키를 HTTPS로만 보낸다
def test_cookies_are_secure_by_default():
    result = load_prod_settings()

    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout) == [True, True, True]


# HTTPS 없이 로컬 compose를 확인할 때만 끈다. 세 쿠키가 같이 꺼져야 로그인이 유지된다
@pytest.mark.parametrize("value", ["false", "0"])
def test_cookie_secure_can_be_turned_off_for_local_http(value):
    result = load_prod_settings(COOKIE_SECURE=value)

    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout) == [False, False, False]


# SECRET_KEY가 32자보다 짧으면 JWT 서명이 약해서 서버가 아예 시작하지 않는다
def test_short_secret_key_stops_startup():
    result = load_prod_settings(SECRET_KEY="short")

    assert result.returncode != 0
    assert "SECRET_KEY" in result.stderr
