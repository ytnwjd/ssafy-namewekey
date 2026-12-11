"""공지 관리 API 테스트 (목록 · 등록 · 수정 · 내리기)."""

import pytest
from django.utils import timezone
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import AccessToken

from apps.accounts.models import Classroom, User
from apps.main.models import Notice

pytestmark = pytest.mark.django_db

URL = "/api/v1/admin/notices/"


def detail_url(pk):
    """수정 주소."""
    return f"{URL}{pk}/"


def make_user(name, classroom=None, **kwargs):
    """승인된 사용자."""
    kwargs.setdefault("status", User.Status.APPROVED)
    kwargs.setdefault("terms_agreed_at", timezone.now())
    return User.objects.create_user(
        f"{name}@example.com", "wekey-test-1234", name=name, classroom=classroom, **kwargs
    )


def client_for(user):
    """access 토큰을 붙인 클라이언트."""
    client = APIClient()
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {AccessToken.for_user(user)}")
    return client


@pytest.fixture
def classes():
    """테스트 전용 반 두 개."""
    return [
        Classroom.objects.create(
            name=f"테스트 99기 서울 {n}반", cohort=99, region="서울", class_number=n
        )
        for n in (1, 2)
    ]


@pytest.fixture
def users(classes):
    """우리 반 반장 · 일반, 다른 반 반장, 루트."""
    mine, other = classes
    return {
        "leader": make_user("leader", mine, role=User.Role.LEADER),
        "member": make_user("member", mine),
        "other_leader": make_user("oleader", other, role=User.Role.LEADER),
        "root": make_user("root", role=User.Role.ROOT),
    }


@pytest.fixture
def notices(classes, users):
    """모든 반 공지, 우리 반 공지(내림 포함), 다른 반 공지."""
    mine, other = classes
    return {
        "global": Notice.objects.create(title="전체", author=users["root"]),
        "mine": Notice.objects.create(title="우리 반", classroom=mine, is_pinned=True),
        "mine_off": Notice.objects.create(title="내린 공지", classroom=mine, is_active=False),
        "other": Notice.objects.create(title="다른 반", classroom=other),
    }


def titles(response):
    """목록 제목만."""
    assert response.status_code == 200
    return [item["title"] for item in response.json()["data"]["results"]]


# 목록


def test_leader_sees_global_and_own_class(users, notices):
    response = client_for(users["leader"]).get(URL)

    # 게시 중 먼저 → 고정 먼저 → 최신순
    assert titles(response) == ["우리 반", "전체", "내린 공지"]


def test_root_sees_all_and_can_pick_class(users, notices, classes):
    client = client_for(users["root"])

    assert set(titles(client.get(URL))) == {"전체", "우리 반", "내린 공지", "다른 반"}
    assert titles(client.get(URL, {"class_id": classes[1].id})) == ["다른 반"]


def test_filter_by_active(users, notices):
    client = client_for(users["leader"])

    assert titles(client.get(URL, {"is_active": "false"})) == ["내린 공지"]
    assert titles(client.get(URL, {"is_active": "true"})) == ["우리 반", "전체"]


def test_list_item_shape(users, notices):
    item = client_for(users["root"]).get(URL, {"is_active": "true"}).json()["data"]["results"]
    global_notice = next(row for row in item if row["title"] == "전체")

    assert global_notice["class"] is None
    assert global_notice["author"] == {"id": users["root"].id, "name": "root"}
    assert set(global_notice) >= {"body", "is_pinned", "is_active", "created_at", "updated_at"}


def test_member_cannot_use_admin_api(users, notices):
    client = client_for(users["member"])

    assert client.get(URL).status_code == 403
    assert client.post(URL, {"title": "x"}, format="json").status_code == 403


# 등록


def test_leader_creates_in_own_class_even_if_other_class_sent(users, classes):
    body = {"title": "모의 면접 안내", "body": "**금요일**", "class_id": classes[1].id}
    response = client_for(users["leader"]).post(URL, body, format="json")

    assert response.status_code == 201
    notice = Notice.objects.get()
    assert notice.classroom == classes[0]
    assert notice.author == users["leader"]
    assert response.json()["data"]["class"]["id"] == classes[0].id


def test_root_creates_global_or_class_notice(users, classes):
    client = client_for(users["root"])

    global_response = client.post(URL, {"title": "전체 공지"}, format="json")
    class_response = client.post(
        URL, {"title": "2반 공지", "class_id": classes[1].id, "is_pinned": True}, format="json"
    )

    assert global_response.json()["data"]["class"] is None
    assert class_response.json()["data"]["class"]["id"] == classes[1].id
    assert class_response.json()["data"]["is_pinned"] is True


@pytest.mark.parametrize(
    ("body", "field"),
    [
        ({}, "title"),
        ({"title": "x" * 151}, "title"),
        ({"title": "x", "class_id": 999999}, "class_id"),
    ],
)
def test_create_validation(users, body, field):
    response = client_for(users["root"]).post(URL, body, format="json")

    assert response.status_code == 400
    assert field in response.json()["details"]


# 수정 · 내리기


def test_leader_updates_only_sent_fields(users, notices):
    notice = notices["mine"]
    response = client_for(users["leader"]).patch(
        detail_url(notice.id), {"is_active": False}, format="json"
    )

    assert response.status_code == 200
    notice.refresh_from_db()
    assert notice.is_active is False
    assert notice.is_pinned is True
    assert notice.title == "우리 반"


def test_leader_cannot_update_global_notice(users, notices):
    response = client_for(users["leader"]).patch(
        detail_url(notices["global"].id), {"title": "x"}, format="json"
    )

    assert response.status_code == 403


def test_leader_cannot_see_other_class_notice(users, notices):
    response = client_for(users["leader"]).patch(
        detail_url(notices["other"].id), {"title": "x"}, format="json"
    )

    assert response.status_code == 404


def test_root_updates_any_and_class_is_fixed(users, notices, classes):
    notice = notices["other"]
    response = client_for(users["root"]).patch(
        detail_url(notice.id), {"title": "고침", "class_id": None}, format="json"
    )

    assert response.status_code == 200
    notice.refresh_from_db()
    assert notice.title == "고침"
    assert notice.classroom == classes[1]
