"""JWT 발급 · 회전 · 폐기와 refresh 쿠키."""

from django.conf import settings
from django.db import transaction
from rest_framework_simplejwt.exceptions import InvalidToken, TokenError
from rest_framework_simplejwt.tokens import RefreshToken

from apps.accounts.models import User

REFRESH_COOKIE = "refresh_token"
REFRESH_COOKIE_PATH = "/api/v1/auth/"
REFRESH_COOKIE_SAMESITE = "Lax"


def rotate_refresh(raw_token):
    """refresh를 폐기하고 새 refresh를 돌려준다. 쓸 수 없는 토큰이면 401."""
    try:
        token = RefreshToken(raw_token)
        user = User.objects.get(pk=token["user_id"], is_active=True)
    except (TokenError, KeyError, User.DoesNotExist) as e:
        raise InvalidToken() from e

    with transaction.atomic():
        # 같은 토큰으로 동시에 요청해도 폐기에 성공한 한 번만 새 토큰을 받는다
        _, created = token.blacklist()
        if not created:
            raise InvalidToken()
        return RefreshToken.for_user(user)


def revoke_refresh(raw_token):
    """refresh를 폐기한다. 이미 쓸 수 없는 토큰이면 그대로 둔다."""
    try:
        RefreshToken(raw_token).blacklist()
    except TokenError:
        pass


def set_refresh_cookie(response, refresh):
    """refresh를 JS가 읽을 수 없는 쿠키로 보낸다."""
    response.set_cookie(
        REFRESH_COOKIE,
        str(refresh),
        max_age=settings.SIMPLE_JWT["REFRESH_TOKEN_LIFETIME"],
        path=REFRESH_COOKIE_PATH,
        secure=settings.REFRESH_COOKIE_SECURE,
        httponly=True,
        samesite=REFRESH_COOKIE_SAMESITE,
    )


def delete_refresh_cookie(response):
    """refresh 쿠키를 지운다."""
    response.delete_cookie(
        REFRESH_COOKIE, path=REFRESH_COOKIE_PATH, samesite=REFRESH_COOKIE_SAMESITE
    )
