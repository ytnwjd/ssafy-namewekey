"""마이페이지 기본 정보 조회 · 수정 API."""

from concurrent.futures import ThreadPoolExecutor
from threading import Barrier, BrokenBarrierError

import pytest
from django.db import connection
from django.utils import timezone
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import AccessToken

from apps.accounts.models import Classroom, User
from apps.profiles.models import JobRole, Skill, UserDesiredRole, UserSkill

pytestmark = pytest.mark.django_db

URL = "/api/v1/users/me/profile/"


@pytest.fixture
def classroom():
    classroom, _ = Classroom.objects.get_or_create(
        cohort=16, region="대전", class_number=5, defaults={"name": "16기 대전 5반"}
    )
    return classroom


def make_user(name, classroom=None, **kwargs):
    kwargs.setdefault("terms_agreed_at", timezone.now())
    kwargs.setdefault("status", User.Status.APPROVED)
    return User.objects.create_user(
        f"{name}@example.com", "wekey-test-1234", name=name, classroom=classroom, **kwargs
    )


def client_for(user):
    client = APIClient()
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {AccessToken.for_user(user)}")
    return client


def set_roles(user, *slugs):
    for priority, slug in enumerate(slugs, start=1):
        UserDesiredRole.objects.create(
            user=user, job_role=JobRole.objects.get(slug=slug), priority=priority
        )


@pytest.fixture
def user(classroom):
    user = make_user("김싸피", classroom, headline="백엔드를 꿈꿔요")
    set_roles(user, "frontend", "backend")
    return user


def role_slugs(data):
    return [role["slug"] for role in data["desired_roles"]]


# 조회


def test_get_profile(user, classroom):
    django = Skill.objects.create(slug="django", name="Django", category="backend")
    vue = Skill.objects.create(slug="vue", name="Vue", category="frontend")
    git = Skill.objects.create(slug="git", name="Git", category="tool")
    UserSkill.objects.create(user=user, skill=vue, level=1)
    UserSkill.objects.create(user=user, skill=django, level=2)
    UserSkill.objects.create(user=user, skill=git, level=0)

    res = client_for(user).get(URL)

    assert res.status_code == 200
    data = res.json()["data"]
    assert data["name"] == "김싸피"
    assert data["email"] == "김싸피@example.com"
    assert data["class"] == {"id": classroom.pk, "name": classroom.name}
    assert data["headline"] == "백엔드를 꿈꿔요"
    assert data["github_url"] == ""
    assert data["is_demo_consented"] is False
    # 희망 직군은 우선순위순
    assert data["desired_roles"] == [
        {"slug": "frontend", "name": "프론트엔드"},
        {"slug": "backend", "name": "백엔드"},
    ]
    # 보유 기술은 숙련도 높은 순, 경험 없음도 포함
    assert [skill["slug"] for skill in data["skills"]] == ["django", "vue", "git"]
    assert data["skills"][0] == {"slug": "django", "name": "Django", "level": 2}


def test_root_has_no_class():
    root = User.objects.create_superuser("root@example.com", "wekey-test-1234", name="루트")

    res = client_for(root).get(URL)

    assert res.status_code == 200
    assert res.json()["data"]["class"] is None


@pytest.mark.parametrize("status", [User.Status.PENDING, User.Status.REJECTED])
def test_unapproved_user_forbidden(classroom, status):
    user = make_user("대기", classroom, status=status)

    assert client_for(user).get(URL).status_code == 403
    assert client_for(user).patch(URL, {"headline": "x"}).status_code == 403


def test_login_required():
    assert APIClient().get(URL).status_code == 401


# 수정


def test_patch_only_sent_fields(user):
    res = client_for(user).patch(URL, {"headline": "  데이터 엔지니어  "})

    assert res.status_code == 200
    data = res.json()["data"]
    assert data["headline"] == "데이터 엔지니어"
    # 보내지 않은 희망 직군은 그대로
    assert role_slugs(data) == ["frontend", "backend"]
    user.refresh_from_db()
    assert user.headline == "데이터 엔지니어"


def test_patch_all_fields(user):
    body = {
        "headline": "",
        "github_url": "http://www.github.com/ssafy-kim/",
        "desired_roles": ["data", "frontend", "ai"],
        "is_demo_consented": True,
    }

    res = client_for(user).patch(URL, body)

    assert res.status_code == 200
    data = res.json()["data"]
    assert data["headline"] == ""
    # https · github.com으로 맞추고 끝의 /는 뗀다
    assert data["github_url"] == "https://github.com/ssafy-kim"
    assert data["is_demo_consented"] is True
    assert role_slugs(data) == ["data", "frontend", "ai"]
    saved = UserDesiredRole.objects.filter(user=user).order_by("priority")
    assert [(item.job_role.slug, item.priority) for item in saved] == [
        ("data", 1),
        ("frontend", 2),
        ("ai", 3),
    ]


@pytest.mark.django_db(transaction=True, serialized_rollback=True)
def test_concurrent_role_updates_run_one_by_one(user, monkeypatch):
    """같은 사람이 희망 직군을 동시에 두 번 바꿔도 둘 다 200, 결과는 한 요청의 값이다.

    지운 뒤 다시 넣기 직전에 두 요청이 만나도록 기다리게 한다. 잠금이 있으면 뒤 요청은
    사용자 행에서 기다리므로 만나지 못하고 1초 뒤 앞 요청이 먼저 끝난다.
    """
    barrier = Barrier(2)
    bulk_create = UserDesiredRole.objects.bulk_create

    def meet_then_create(*args, **kwargs):
        try:
            barrier.wait(timeout=1)
        except BrokenBarrierError:
            pass
        return bulk_create(*args, **kwargs)

    monkeypatch.setattr(UserDesiredRole.objects, "bulk_create", meet_then_create)

    def patch(slugs):
        try:
            return client_for(user).patch(URL, {"desired_roles": slugs}, format="json").status_code
        finally:
            connection.close()

    requests = [["backend"], ["data", "ai"]]
    with ThreadPoolExecutor(2) as pool:
        results = list(pool.map(patch, requests))

    assert results == [200, 200]
    saved = list(
        UserDesiredRole.objects.filter(user=user)
        .order_by("priority")
        .values_list("job_role__slug", flat=True)
    )
    assert saved in requests


def test_reorder_roles(user):
    res = client_for(user).patch(URL, {"desired_roles": ["backend", "frontend"]})

    assert res.status_code == 200
    assert role_slugs(res.json()["data"]) == ["backend", "frontend"]


def test_clear_github(user):
    user.github_url = "https://github.com/old"
    user.save()

    res = client_for(user).patch(URL, {"github_url": ""})

    assert res.json()["data"]["github_url"] == ""


def test_read_only_fields_ignored(user, classroom):
    other = Classroom.objects.create(cohort=16, region="서울", class_number=1, name="16기 서울 1반")

    res = client_for(user).patch(
        URL, {"name": "바꾼 이름", "email": "x@example.com", "class_id": other.pk}
    )

    assert res.status_code == 200
    user.refresh_from_db()
    assert (user.name, user.classroom_id) == ("김싸피", classroom.pk)
    assert user.email == "김싸피@example.com"


@pytest.mark.parametrize(
    "body",
    [
        {"headline": "가" * 101},
        {"github_url": "https://gitlab.com/ssafy"},
        {"github_url": "https://github.com/"},
        {"github_url": "github 주소"},
        {"desired_roles": []},
        {"desired_roles": ["backend", "frontend", "data", "ai"]},
        {"desired_roles": ["backend", "backend"]},
        {"desired_roles": ["designer"]},
        {"is_demo_consented": "maybe"},
    ],
)
def test_invalid_body(user, body):
    res = client_for(user).patch(URL, body)

    assert res.status_code == 400
    assert res.json()["code"] == "VALIDATION_ERROR"
    # 하나라도 틀리면 아무것도 바뀌지 않는다
    user.refresh_from_db()
    assert user.headline == "백엔드를 꿈꿔요"
    assert role_slugs(client_for(user).get(URL).json()["data"]) == ["frontend", "backend"]


def test_role_recommendations(user, classroom, monkeypatch, tmp_path):
    import json

    url = "/api/v1/users/me/recommended-roles/"
    model = tmp_path / "role_model.json"
    monkeypatch.setenv("JOB_ROLE_MODEL_FILE", str(model))
    client = client_for(user)
    assert APIClient().get(url).status_code == 401
    skill = Skill.objects.create(slug="sql", name="SQL", category="database", roles=["data"])
    UserSkill.objects.create(user=make_user("다른회원", classroom), skill=skill, level=2)
    own = UserSkill.objects.create(user=user, skill=skill, level=0)
    assert client.get(url).data["roles"] == []
    own.level = 1
    own.save()
    result = client.get(url).data
    assert result["method"] == "dictionary"
    assert result["roles"][0]["slug"] == "data"
    model.write_text(
        json.dumps(
            {
                "roles": ["data", "backend"],
                "vocabulary": ["sql"],
                "pi": [-1, -1],
                "theta": [[-2], [-1]],
            }
        )
    )
    result = client.get(url).data
    assert result["method"] == "spark_ml"
    assert result["roles"][0]["slug"] == "backend"


def test_role_recommendation_limits_and_invalid_model(user, monkeypatch, tmp_path):
    import json

    url = "/api/v1/users/me/recommended-roles/"
    model = tmp_path / "role_model.json"
    monkeypatch.setenv("JOB_ROLE_MODEL_FILE", str(model))
    client = client_for(user)
    skill = Skill.objects.create(
        slug="sql", name="SQL", category="database", roles=["data", "backend", "frontend", "ai"]
    )
    UserSkill.objects.create(user=user, skill=skill, level=2)
    assert len(client.get(url).data["roles"]) == 3

    model.write_text(
        json.dumps(
            {
                "roles": ["data", "backend", "frontend", "ai"],
                "vocabulary": ["sql"],
                "pi": [-1] * 4,
                "theta": [[-4], [-1], [-2], [-3]],
            }
        )
    )
    data = client.get(url).data
    assert data["method"] == "spark_ml"
    assert [role["slug"] for role in data["roles"]] == ["backend", "frontend", "ai"]

    for invalid in (
        "not json",
        json.dumps(
            {
                "roles": ["backend"],
                "vocabulary": ["sql"],
                "pi": [-1],
                "theta": [[]],
            }
        ),
    ):
        model.write_text(invalid)
        response = client.get(url)
        assert response.status_code == 503
        assert response.json()["code"] == "ROLE_MODEL_UNAVAILABLE"
