"""회원가입 API 테스트."""

from concurrent.futures import ThreadPoolExecutor
from io import StringIO
from threading import Barrier

import pytest
from django.core.management import call_command
from django.db import IntegrityError, connection
from django.utils import timezone
from drf_spectacular.generators import SchemaGenerator
from rest_framework.test import APIClient

from apps.accounts import signup
from apps.accounts.models import Classroom, User
from apps.profiles.models import JobRole, Skill, UserDesiredRole, UserSkill

pytestmark = pytest.mark.django_db

SIGNUP = "/api/v1/auth/signup/"
LOGIN = "/api/v1/auth/login/"
PASSWORD = "wekey-test-1234"
EMAIL = "new@example.com"


def make_body(**kwargs):
    """올바른 가입 요청 본문. kwargs로 일부를 바꾼다."""
    body = {
        "email": EMAIL,
        "password": PASSWORD,
        "name": "김싸피",
        "class_id": Classroom.objects.get(class_number=5).pk,
        "skills": [],
        "desired_roles": ["backend"],
        "terms_agreed": True,
    }
    return body | kwargs


def post(body=None, **kwargs):
    """가입을 요청한다."""
    return APIClient().post(SIGNUP, make_body(**kwargs) if body is None else body)


def make_user(email=EMAIL):
    """이미 가입한 사용자를 만든다."""
    return User.objects.create_user(email, PASSWORD, name="기존", terms_agreed_at=timezone.now())


def assert_nothing_saved():
    """사용자 · 보유 기술 · 희망 직군이 하나도 저장되지 않았는지 확인한다."""
    for model in (User, UserSkill, UserDesiredRole):
        assert not model.objects.exists()


@pytest.fixture
def skills():
    """고를 수 있는 기술 두 개와 고를 수 없는 개념 하나."""
    return [
        Skill.objects.create(slug=slug, name=slug, category=category)
        for slug, category in (
            ("python", "language"),
            ("django", "backend"),
            ("rest-api", "concept"),
        )
    ]


# 성공


def test_signup(skills):
    before = timezone.now()
    response = post(
        email="  New@Example.COM ",
        name=" 김싸피 ",
        skills=[{"skill_slug": "django", "level": 2}, {"skill_slug": "python", "level": 0}],
        desired_roles=["data", "backend", "ai"],
        is_demo_consented=True,
    )
    user = User.objects.get()
    assert response.status_code == 201
    assert response.json() == {
        "code": "SUCCESS",
        "message": None,
        "data": {"id": user.pk, "email": EMAIL, "name": "김싸피", "status": "pending"},
    }
    assert (user.email, user.name, user.classroom.class_number) == (EMAIL, "김싸피", 5)
    assert (user.status, user.role) == (User.Status.PENDING, User.Role.MEMBER)
    assert before <= user.terms_agreed_at <= timezone.now()
    assert user.is_demo_consented
    assert user.check_password(PASSWORD)
    assert set(user.user_skills.values_list("skill__slug", "level")) == {
        ("django", 2),
        ("python", 0),
    }
    assert list(
        user.desired_roles.order_by("priority").values_list("job_role__slug", "priority")
    ) == [("data", 1), ("backend", 2), ("ai", 3)]


def test_optional_fields():
    body = make_body()
    del body["skills"]
    assert post(body).status_code == 201
    user = User.objects.get()
    assert not user.user_skills.exists()
    assert not user.is_demo_consented


def test_signup_does_not_log_in():
    response = post()
    assert not response.cookies
    assert "access" not in response.json()["data"]


def test_new_user_can_log_in_and_waits_for_approval():
    post()
    client = APIClient()
    data = client.post(LOGIN, {"email": EMAIL, "password": PASSWORD}).json()["data"]
    assert data["user"]["status"] == "pending"
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {data['access']}")
    assert client.get("/api/v1/admin/signup-requests/").json()["code"] == "ACCOUNT_NOT_APPROVED"


def test_new_user_appears_in_signup_requests():
    root = User.objects.create_superuser("root@example.com", PASSWORD, name="루트")
    post()
    client = APIClient()
    client.force_authenticate(root)
    results = client.get("/api/v1/admin/signup-requests/").json()["data"]["results"]
    assert [row["email"] for row in results] == [EMAIL]


def test_expired_token_is_ignored():
    client = APIClient()
    client.credentials(HTTP_AUTHORIZATION="Bearer expired")
    assert client.post(SIGNUP, make_body()).status_code == 201


def test_privileged_fields_are_ignored():
    response = post(
        id=999,
        role="root",
        status="approved",
        is_staff=True,
        is_superuser=True,
        is_active=False,
        reviewed_at="2026-12-01T00:00:00+09:00",
    )
    user = User.objects.get()
    assert response.status_code == 201
    assert (user.role, user.status) == ("member", "pending")
    assert (user.is_staff, user.is_superuser, user.is_active) == (False, False, True)
    assert user.reviewed_at is None
    assert user.pk != 999


# 입력 검증


@pytest.mark.parametrize(
    "field",
    ["email", "password", "name", "class_id", "desired_roles", "terms_agreed"],
)
@pytest.mark.parametrize("is_null", [True, False])
def test_required_fields(field, is_null):
    body = make_body()
    if is_null:
        body[field] = None
    else:
        del body[field]
    response = post(body)
    assert response.status_code == 400
    assert list(response.json()["details"]) == [field]
    assert_nothing_saved()


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("email", "not-email"),
        ("email", f"{'a' * 250}@b.com"),
        ("name", "   "),
        ("name", "가" * 31),
        ("name", "김\x00싸피"),
        ("class_id", 0),
        ("class_id", 10**30),
        ("class_id", "반"),
        ("class_id", True),
        ("terms_agreed", False),
        ("is_demo_consented", None),
        ("desired_roles", []),
        ("desired_roles", "backend"),
        ("desired_roles", ["backend", "backend"]),
        ("desired_roles", ["backend", "unknown"]),
        ("desired_roles", ["Backend"]),
        ("desired_roles", ["backend", "ai", "data", "devops"]),
        ("skills", None),
        ("skills", {}),
        ("skills", ["python"]),
        ("skills", [{"skill_slug": "python"}]),
        ("skills", [{"level": 1}]),
        ("skills", [{"skill_slug": "python", "level": 3}]),
        ("skills", [{"skill_slug": "python", "level": -1}]),
        ("skills", [{"skill_slug": "python", "level": None}]),
        ("skills", [{"skill_slug": "unknown", "level": 1}]),
        ("skills", [{"skill_slug": "rest-api", "level": 1}]),
        ("skills", [{"skill_slug": "python", "level": level} for level in (1, 2)]),
    ],
)
def test_invalid_value(skills, field, value):
    response = post(**{field: value})
    assert response.status_code == 400
    assert response.json()["code"] == "VALIDATION_ERROR"
    assert list(response.json()["details"]) == [field]
    assert_nothing_saved()


@pytest.mark.parametrize(
    ("field", "value", "message"),
    [
        ("desired_roles", ["ai", "ai"], "같은 직군을 두 번 고를 수 없어요."),
        ("desired_roles", ["unknown"], "선택할 수 없는 직군이 있어요."),
        (
            "skills",
            [{"skill_slug": "python", "level": 1}] * 2,
            "같은 기술을 두 번 고를 수 없어요.",
        ),
        (
            "skills",
            [{"skill_slug": "rest-api", "level": 1}],
            "선택할 수 없는 기술이 있어요.",
        ),
    ],
)
def test_choice_error_message(skills, field, value, message):
    assert post(**{field: value}).json()["details"] == {field: [message]}


@pytest.mark.parametrize(("count", "status"), [(30, 201), (31, 400)])
def test_skill_count_limit(count, status):
    made = Skill.objects.bulk_create(
        Skill(slug=f"skill-{i}", name=f"skill-{i}", category="tool") for i in range(count)
    )
    response = post(skills=[{"skill_slug": skill.slug, "level": 1} for skill in made])
    assert response.status_code == status
    assert UserSkill.objects.count() == (count if status == 201 else 0)


def test_inactive_class_is_rejected():
    Classroom.objects.update(is_active=False)
    response = post()
    assert response.status_code == 400
    assert list(response.json()["details"]) == ["class_id"]


@pytest.mark.parametrize(
    ("password", "message"),
    [
        ("we1-x9k", "비밀번호는 8자 이상이어야 해요."),
        ("wekey-test", "비밀번호는 영문과 숫자를 모두 포함해야 해요."),
        ("8391047265", "비밀번호는 영문과 숫자를 모두 포함해야 해요."),
        ("비밀번호열자리12345", "비밀번호는 영문과 숫자를 모두 포함해야 해요."),
        ("wekeytest١٢٣", "비밀번호는 영문과 숫자를 모두 포함해야 해요."),
        ("password1", "너무 흔한 비밀번호예요. 다른 비밀번호를 입력해 주세요."),
        ("new1@example.com", "이메일과 비슷한 비밀번호는 쓸 수 없어요."),
    ],
)
def test_weak_password(password, message):
    response = post(password=password)
    assert response.status_code == 400
    assert response.json()["details"] == {"password": [message]}
    assert_nothing_saved()


@pytest.mark.parametrize("password", ["x7k-q2mz", "wekey 한글 1", " lead1ng space "])
def test_valid_password_is_kept_as_is(password):
    assert post(password=password).status_code == 201
    assert User.objects.get().check_password(password)


@pytest.mark.parametrize(("length", "status"), [(128, 201), (129, 400)])
def test_password_length_limit(length, status):
    assert post(password="a1" * 64 + "a" * (length - 128)).status_code == status


@pytest.mark.parametrize("fmt", ["multipart", None])
def test_only_json_is_accepted(fmt):
    client = APIClient()
    if fmt:
        response = client.post(SIGNUP, {"email": EMAIL}, format=fmt)
    else:
        response = client.post(SIGNUP, "email=a", content_type="application/x-www-form-urlencoded")
    assert response.status_code == 415


@pytest.mark.parametrize("body", [[], "text", 1])
def test_body_must_be_object(body):
    assert APIClient().post(SIGNUP, body, format="json").status_code == 400


def test_password_is_never_returned():
    for response in (post(), post(), post(password="short")):
        assert PASSWORD not in response.content.decode()


# 이메일 중복 · 함께 저장


@pytest.mark.parametrize("email", [EMAIL, "NEW@Example.com", f" {EMAIL} "])
def test_duplicated_email(email):
    existing = make_user()
    response = post(email=email)
    assert response.status_code == 409
    message = "이미 사용 중인 이메일이에요."
    assert response.json() == {
        "code": "EMAIL_DUPLICATED",
        "message": message,
        "data": None,
        "details": {"email": [message]},
    }
    assert User.objects.get() == existing
    assert not UserDesiredRole.objects.exists()


@pytest.mark.parametrize("model", [UserSkill, UserDesiredRole])
def test_nothing_is_saved_when_any_part_fails(monkeypatch, skills, model):
    def fail(*args, **kwargs):
        """이메일과 상관없는 DB 오류를 흉내 낸다."""
        raise IntegrityError("다른 제약")

    monkeypatch.setattr(model.objects, "bulk_create", fail)
    response = post(skills=[{"skill_slug": "python", "level": 1}])
    assert response.status_code == 500
    assert response.json()["code"] == "INTERNAL_ERROR"
    assert_nothing_saved()


def test_query_count_does_not_grow(skills, django_assert_num_queries):
    body = make_body(
        skills=[{"skill_slug": slug, "level": 1} for slug in ("python", "django")],
        desired_roles=["backend", "ai", "data"],
    )
    # 반 · 기술 · 직군 · 중복 확인 · savepoint 2 · 저장 3
    with django_assert_num_queries(9):
        assert post(body).status_code == 201


@pytest.mark.django_db(transaction=True, serialized_rollback=True)
def test_simultaneous_signup_succeeds_once(monkeypatch):
    body = make_body()
    barrier = Barrier(3)
    real_create = User.objects.create_user

    def create_user(*args, **kwargs):
        """세 요청이 모두 중복 확인을 통과한 뒤에 저장하게 한다."""
        barrier.wait(timeout=10)
        return real_create(*args, **kwargs)

    def run(_):
        """가입 1회."""
        try:
            return post(body).status_code
        finally:
            connection.close()

    monkeypatch.setattr(signup.User.objects, "create_user", create_user)
    with ThreadPoolExecutor(3) as pool:
        statuses = sorted(pool.map(run, range(3)))

    assert statuses == [201, 409, 409]
    assert User.objects.count() == UserDesiredRole.objects.count() == 1


# 설정 · 문서


def test_job_roles_are_seeded():
    assert JobRole.objects.filter(slug="backend").exists()


def test_settings_have_no_warning():
    call_command("check", fail_level="WARNING")


def test_schema():
    operation = SchemaGenerator().get_schema(request=None, public=True)["paths"][SIGNUP]["post"]
    assert operation["tags"] == ["auth"]
    assert {"201", "400", "409"} <= set(operation["responses"])
    assert not {"401", "403"} & set(operation["responses"])


def test_schema_has_no_warning():
    # serializer 이름이 겹치면 Swagger가 한쪽을 잘못 보여 준다
    call_command("spectacular", validate=True, fail_on_warn=True, stdout=StringIO())
