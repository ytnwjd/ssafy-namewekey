"""인증 · 내 정보 · 반 목록 API 테스트."""

import time
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from threading import Barrier

import pytest
from django.core.cache import cache
from django.db import connection
from django.test import Client
from django.utils import timezone
from drf_spectacular.generators import SchemaGenerator
from rest_framework.exceptions import AuthenticationFailed
from rest_framework.test import APIClient
from rest_framework_simplejwt.token_blacklist.models import BlacklistedToken, OutstandingToken
from rest_framework_simplejwt.tokens import AccessToken, RefreshToken

from apps.accounts import login_limit, tokens
from apps.accounts.models import Classroom, User
from apps.wiki.services import create_personal_wiki

pytestmark = pytest.mark.django_db

PASSWORD = "wekey-test-1234"
EMAIL = "member@example.com"
LOGIN = "/api/v1/auth/login/"
LOGOUT = "/api/v1/auth/logout/"
REFRESH = "/api/v1/auth/token/refresh/"
STATUS = "/api/v1/auth/status/"
EMAIL_CHECK = "/api/v1/auth/email-check/"
ME = "/api/v1/users/me/"
CLASSES = "/api/v1/classes/"


def make_user(email=EMAIL, **kwargs):
    """필수 값을 채운 승인된 사용자를 만든다."""
    kwargs.setdefault("name", "테스트")
    kwargs.setdefault("status", User.Status.APPROVED)
    kwargs.setdefault("terms_agreed_at", timezone.now())
    return User.objects.create_user(email, PASSWORD, **kwargs)


def login(client, email=EMAIL, password=PASSWORD):
    """로그인 요청을 보낸다."""
    return client.post(LOGIN, {"email": email, "password": password})


def client_for(user):
    """access 토큰을 붙인 클라이언트를 만든다."""
    client = APIClient()
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {AccessToken.for_user(user)}")
    return client


def fail(client, times, email=EMAIL):
    """틀린 비밀번호로 여러 번 로그인하고 상태 코드를 모은다."""
    return [login(client, email, "wrong-password").status_code for _ in range(times)]


def refresh_with(raw_token):
    """주어진 refresh 쿠키로 재발급을 요청한다."""
    client = APIClient()
    client.cookies[tokens.REFRESH_COOKIE] = raw_token
    return client.post(REFRESH)


@pytest.fixture
def api():
    """비로그인 클라이언트."""
    return APIClient()


@pytest.fixture
def user():
    """반이 있는 승인된 사용자."""
    return make_user(classroom=Classroom.objects.get())


# 로그인


def test_login(api, user):
    response = login(api)
    body = response.json()
    assert response.status_code == 200
    assert set(body["data"]) == {"access", "user"}
    assert body["data"]["user"] == client_for(user).get(ME).json()["data"]
    assert AccessToken(body["data"]["access"])["user_id"] == str(user.pk)
    assert response["Cache-Control"] == "no-store"
    user.refresh_from_db()
    assert user.last_login is not None


@pytest.mark.parametrize("secure", [True, False])
def test_refresh_cookie_options(api, user, settings, secure):
    settings.REFRESH_COOKIE_SECURE = secure
    cookie = login(api).cookies[tokens.REFRESH_COOKIE]
    assert cookie["httponly"]
    assert cookie["samesite"] == "Lax"
    assert cookie["path"] == "/api/v1/auth/"
    assert cookie["max-age"] == 7 * 24 * 60 * 60
    assert bool(cookie["secure"]) is secure


@pytest.mark.parametrize("email", ["MEMBER@Example.com", "  member@example.com "])
def test_login_normalizes_email(api, user, email):
    assert login(api, email).status_code == 200


@pytest.mark.parametrize("status", [User.Status.PENDING, User.Status.REJECTED])
def test_unapproved_user_can_login(api, status):
    make_user(status=status)
    response = login(api)
    assert response.status_code == 200
    assert response.json()["data"]["user"]["status"] == status


def test_login_failures_look_the_same(api, user):
    make_user("stopped@example.com", is_active=False)
    responses = [
        login(api, EMAIL, "wrong"),
        login(api, "nobody@example.com"),
        login(api, "stopped@example.com"),
    ]
    assert {r.status_code for r in responses} == {401}
    assert len({r.content for r in responses}) == 1
    assert responses[0].json()["code"] == "LOGIN_FAILED"
    assert not any(r.cookies for r in responses)


def test_password_is_not_trimmed(api, user):
    assert login(api, EMAIL, f" {PASSWORD}").status_code == 401


def test_login_ignores_invalid_access(api, user):
    api.credentials(HTTP_AUTHORIZATION="Bearer broken")
    assert login(api).status_code == 200


@pytest.mark.parametrize(
    "body",
    [
        {},
        [],
        {"email": "not-email", "password": "a"},
        {"email": EMAIL, "password": ""},
        {"email": EMAIL, "password": "a" * 129},
        {"email": f"a\x00{EMAIL}", "password": "a"},
    ],
)
def test_login_validation(api, body):
    response = api.post(LOGIN, body)
    assert response.status_code == 400
    assert response.json()["code"] == "VALIDATION_ERROR"


def test_login_accepts_only_json(api, user):
    response = api.post(LOGIN, {"email": EMAIL, "password": PASSWORD}, format="multipart")
    assert response.status_code == 415
    assert not response.cookies


# 로그인 실패 제한


def test_fifth_failure_locks(api, user):
    assert fail(api, 5) == [401, 401, 401, 401, 429]
    response = login(api)
    assert response.status_code == 429
    body = response.json()
    assert body["code"] == "TOO_MANY_REQUESTS"
    assert "10분" in body["message"]
    assert 590 <= body["details"]["retry_after"] <= 600
    assert not response.cookies


def test_unknown_email_is_limited_too(api):
    assert fail(api, 6, "nobody@example.com") == [401, 401, 401, 401, 429, 429]


def test_limit_counts_email_variants_together(api, user):
    assert fail(api, 4) == [401] * 4
    assert fail(api, 1, EMAIL.upper()) == [429]


def test_limit_is_per_email(api, user):
    fail(api, 5, "nobody@example.com")
    assert login(api).status_code == 200


def test_success_resets_count(api, user):
    fail(api, 4)
    assert login(api).status_code == 200
    assert fail(api, 4) == [401] * 4


def test_fifth_attempt_can_succeed(api, user):
    fail(api, 4)
    assert login(api).status_code == 200
    assert login(api).status_code == 200


def test_invalid_input_is_not_counted(api, user):
    for _ in range(10):
        api.post(LOGIN, {"email": EMAIL, "password": ""})
    assert fail(api, 4) == [401] * 4


def test_lock_ends_after_ten_minutes(api, user, monkeypatch):
    real_time = time.time
    start = real_time()
    fail(api, 5)
    monkeypatch.setattr("time.time", lambda: start + login_limit.LOCK_SECONDS - 5)
    assert login(api).status_code == 429
    monkeypatch.setattr("time.time", lambda: real_time() + login_limit.LOCK_SECONDS + 5)
    assert fail(api, 1) == [401]
    assert login(api).status_code == 200


def test_count_survives_slow_failures(api, user, monkeypatch):
    start = time.time()
    fail(api, 4)
    monkeypatch.setattr("time.time", lambda: start + login_limit.LOCK_SECONDS * 2)
    assert fail(api, 1) == [429]


def test_simultaneous_attempts_cannot_pass_limit():
    def attempt(_):
        """시도 1회. 통과하면 True."""
        try:
            login_limit.start_attempt(EMAIL)
        except login_limit.LoginLocked:
            return False
        return True

    with ThreadPoolExecutor(8) as pool:
        assert sum(pool.map(attempt, range(40))) == login_limit.MAX_FAILURES


def test_limit_key_normalizes_email():
    assert login_limit.start_attempt(EMAIL) == 1
    assert login_limit.start_attempt(EMAIL.upper()) == 2


def test_cache_key_hides_email():
    login_limit.start_attempt(EMAIL)
    assert not any(EMAIL in key for key in cache._cache)


# 재발급


def test_refresh_rotates(api, user):
    old = login(api).cookies[tokens.REFRESH_COOKIE].value
    response = api.post(REFRESH)
    new = response.cookies[tokens.REFRESH_COOKIE].value
    assert response.status_code == 200
    assert response["Cache-Control"] == "no-store"
    assert set(response.json()["data"]) == {"access"}
    assert new != old
    assert client_for(user).get(ME).status_code == 200

    reused = refresh_with(old)
    assert reused.status_code == 401
    assert reused.json()["code"] == "TOKEN_INVALID"
    assert not reused.cookies  # 다른 탭이 받은 새 쿠키를 지우지 않는다
    assert refresh_with(new).status_code == 200


def test_refresh_without_cookie(api):
    response = api.post(REFRESH)
    assert response.status_code == 401
    assert response.json()["code"] == "TOKEN_INVALID"


def test_refresh_rejects_bad_tokens(user):
    expired = RefreshToken.for_user(user)
    expired.set_exp(lifetime=-timedelta(seconds=1))
    for raw_token in ["broken", str(expired), str(AccessToken.for_user(user))]:
        assert refresh_with(raw_token).status_code == 401


@pytest.mark.parametrize("change", ["deactivate", "delete"])
def test_refresh_rejects_unusable_user(user, change):
    raw_token = str(RefreshToken.for_user(user))
    if change == "deactivate":
        User.objects.update(is_active=False)
    else:
        user.delete()
    assert refresh_with(raw_token).status_code == 401


def test_refresh_works_for_pending_user(api):
    make_user(status=User.Status.PENDING)
    login(api)
    assert api.post(REFRESH).status_code == 200


def test_refresh_ignores_expired_access(api, user):
    login(api)
    api.credentials(HTTP_AUTHORIZATION="Bearer broken")
    assert api.post(REFRESH).status_code == 200


@pytest.mark.django_db(transaction=True, serialized_rollback=True)
def test_simultaneous_refresh_succeeds_once(monkeypatch):
    raw_token = str(RefreshToken.for_user(make_user()))
    barrier = Barrier(2)
    real_blacklist = RefreshToken.blacklist

    def blacklist(self):
        """두 요청이 모두 검증을 통과한 뒤에 폐기하게 한다."""
        barrier.wait(timeout=5)
        return real_blacklist(self)

    def rotate(_):
        """재발급 1회. 성공하면 True."""
        try:
            tokens.rotate_refresh(raw_token)
        except AuthenticationFailed:
            return False
        finally:
            connection.close()
        return True

    monkeypatch.setattr(RefreshToken, "blacklist", blacklist)
    with ThreadPoolExecutor(2) as pool:
        assert sorted(pool.map(rotate, range(2))) == [False, True]


# 로그아웃


@pytest.mark.parametrize("status", User.Status.values)
def test_logout(api, status):
    make_user(status=status)
    response = login(api)
    raw_token = response.cookies[tokens.REFRESH_COOKIE].value
    api.credentials(HTTP_AUTHORIZATION=f"Bearer {response.json()['data']['access']}")

    response = api.post(LOGOUT)
    cookie = response.cookies[tokens.REFRESH_COOKIE]
    assert response.status_code == 200
    assert response.json() == {"code": "SUCCESS", "message": None, "data": None}
    assert (cookie.value, cookie["max-age"], cookie["path"]) == ("", 0, "/api/v1/auth/")
    assert refresh_with(raw_token).status_code == 401


@pytest.mark.parametrize("raw_token", [None, "broken"])
def test_logout_without_usable_cookie(user, raw_token):
    client = client_for(user)
    if raw_token:
        client.cookies[tokens.REFRESH_COOKIE] = raw_token
    assert client.post(LOGOUT).status_code == 200
    assert not BlacklistedToken.objects.exists()


def test_logout_keeps_other_devices(user):
    phone, laptop = APIClient(), APIClient()
    login(phone)
    access = login(laptop).json()["data"]["access"]
    laptop.credentials(HTTP_AUTHORIZATION=f"Bearer {access}")
    laptop.post(LOGOUT)
    assert OutstandingToken.objects.count() == 2
    assert phone.post(REFRESH).status_code == 200


@pytest.mark.parametrize(("method", "url"), [("post", LOGOUT), ("get", STATUS), ("get", ME)])
def test_login_required(api, method, url):
    response = getattr(api, method)(url)
    assert response.status_code == 401
    assert response.json()["code"] == "TOKEN_INVALID"


# 승인 상태 · 내 정보


@pytest.mark.parametrize(
    ("status", "reason"), [("pending", ""), ("approved", ""), ("rejected", "반이 달라요")]
)
def test_auth_status(status, reason):
    user = make_user(status=status, rejected_reason="반이 달라요")
    data = client_for(user).get(STATUS).json()["data"]
    assert data == {"status": status, "rejected_reason": reason}


@pytest.mark.parametrize("status", User.Status.values)
def test_me(status):
    classroom = Classroom.objects.get()
    user = make_user(status=status, classroom=classroom)
    assert client_for(user).get(ME).json()["data"] == {
        "id": user.pk,
        "name": "테스트",
        "email": EMAIL,
        "status": status,
        "role": "member",
        "profile_image": "",
        "wiki_document_id": None,
        "class": {"id": classroom.pk, "name": "16기 대전 5반"},
    }


def test_me_has_my_wiki_document_id():
    classroom = Classroom.objects.get()
    user = make_user(status="approved", classroom=classroom)
    document = create_personal_wiki(user)
    assert client_for(user).get(ME).json()["data"]["wiki_document_id"] == document.pk


def test_root_has_no_class():
    root = User.objects.create_superuser("root@example.com", PASSWORD, name="루트")
    data = client_for(root).get(ME).json()["data"]
    assert (data["role"], data["class"]) == ("root", None)


# 이메일 중복 확인 · 반 목록


@pytest.mark.parametrize(
    ("email", "is_available"),
    [(EMAIL, False), ("MEMBER@EXAMPLE.COM", False), ("new@example.com", True)],
)
def test_email_check(api, user, email, is_available):
    response = api.post(EMAIL_CHECK, {"email": email})
    assert response.status_code == 200
    assert response.json()["data"] == {"is_available": is_available}


@pytest.mark.parametrize(
    "body", [{}, {"email": ""}, {"email": "a"}, {"email": "a" * 300 + "@b.com"}]
)
def test_email_check_validation(api, body):
    response = api.post(EMAIL_CHECK, body)
    assert response.status_code == 400
    assert "email" in response.json()["details"]


def test_class_list_shows_active_only(api):
    Classroom.objects.create(
        name="숨긴 반", cohort=15, region="서울", class_number=1, is_active=False
    )
    assert api.get(CLASSES).json()["data"] == [
        {
            "id": Classroom.objects.get(is_active=True).pk,
            "name": "16기 대전 5반",
            "cohort": 16,
            "region": "대전",
            "class_number": 5,
        }
    ]


# Swagger


def test_schema_shows_auth_apis():
    paths = SchemaGenerator().get_schema(request=None, public=True)["paths"]
    expected = {LOGIN: "post", LOGOUT: "post", REFRESH: "post", STATUS: "get"}
    expected |= {EMAIL_CHECK: "post", CLASSES: "get"}
    for url, method in expected.items():
        assert paths[url][method]["tags"] == ["auth"]
    assert paths[ME]["get"]["tags"] == ["users"]
    assert {"200", "400", "401", "429"} <= set(paths[LOGIN]["post"]["responses"])
    for status in ("401", "429"):
        content = paths[LOGIN]["post"]["responses"][status]["content"]["application/json"]
        assert content["schema"] == {"$ref": "#/components/schemas/ErrorResponse"}
    assert "403" not in paths[LOGIN]["post"]["responses"]


# 조작한 요청 · Django 관리자 로그인


@pytest.mark.parametrize("depth", [500, 2_000, 100_000])
@pytest.mark.parametrize("wrap", ["%s", '{"email": %s, "password": "x"}'])
def test_deeply_nested_json_is_400(depth, wrap):
    body = wrap % ("[" * depth + "]" * depth)
    client = APIClient(raise_request_exception=False)

    response = client.post("/api/v1/auth/login/", data=body, content_type="application/json")

    assert response.status_code == 400
    assert response.json()["code"] == "VALIDATION_ERROR"


@pytest.fixture
def staff():
    return make_user("staff@example.com", is_staff=True, is_superuser=True)


def admin_login(password, email="staff@example.com"):
    """Django 관리자에 로그인한다. 성공하면 302, 실패하면 폼을 다시 보여 주는 200."""
    return Client().post("/django-admin/login/", {"username": email, "password": password})


def test_django_admin_login_locks_after_five_failures(api, staff):
    assert [admin_login("wrong").status_code for _ in range(5)] == [200] * 5

    locked = admin_login(PASSWORD)

    assert locked.status_code == 200
    assert "로그인에 5번 실패했어요." in locked.content.decode()
    # 화면 로그인과 함께 센다. 한쪽이 막히면 다른 쪽으로 더 시도할 수 없다
    assert login(api, "staff@example.com").status_code == 429


def test_django_admin_login_is_locked_by_api_failures(api, staff):
    fail(api, 5, "staff@example.com")

    assert admin_login(PASSWORD).status_code == 200


def test_django_admin_login_success_resets_count(staff):
    for _ in range(4):
        admin_login("wrong")

    assert admin_login(PASSWORD).status_code == 302
    assert [admin_login("wrong").status_code for _ in range(4)] == [200] * 4
    assert admin_login(PASSWORD).status_code == 302


def test_django_admin_rejects_non_staff_and_keeps_counting(user):
    for _ in range(5):
        assert admin_login(PASSWORD, EMAIL).status_code == 200

    assert "로그인에 5번 실패했어요." in admin_login(PASSWORD, EMAIL).content.decode()
