"""공지 목록 API 테스트 (사용자용)."""

import pytest
from django.utils import timezone
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import AccessToken

from apps.accounts.models import Classroom, User
from apps.main.models import Notice

pytestmark = pytest.mark.django_db

URL = "/api/v1/notices/"


def make_user(name, classroom=None, **kwargs):
    """승인된 사용자."""
    kwargs.setdefault("status", User.Status.APPROVED)
    kwargs.setdefault("terms_agreed_at", timezone.now())
    return User.objects.create_user(
        f"{name}@example.com", "wekey-test-1234", name=name, classroom=classroom, **kwargs
    )


def titles(user, **params):
    """그 사용자가 보는 공지 제목."""
    client = APIClient()
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {AccessToken.for_user(user)}")
    response = client.get(URL, params)
    assert response.status_code == 200
    return [item["title"] for item in response.json()["data"]["results"]]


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
def notices(classes):
    """모든 반 · 우리 반(고정 · 내림) · 다른 반 공지."""
    mine, other = classes
    Notice.objects.create(title="전체")
    Notice.objects.create(title="우리 반 고정", classroom=mine, is_pinned=True)
    Notice.objects.create(title="우리 반 새 공지", classroom=mine)
    Notice.objects.create(title="내린 공지", classroom=mine, is_active=False)
    Notice.objects.create(title="다른 반", classroom=other)


def test_member_sees_global_and_own_active_notices(classes, notices):
    member = make_user("member", classes[0])

    assert titles(member) == ["우리 반 고정", "우리 반 새 공지", "전체"]


def test_root_sees_only_global_notices(notices):
    root = make_user("root", role=User.Role.ROOT)

    assert titles(root) == ["전체"]


def test_main_takes_top_one(classes, notices):
    member = make_user("member", classes[0])

    assert titles(member, page_size=1) == ["우리 반 고정"]


def test_pending_user_cannot_read(classes, notices):
    pending = make_user("pending", classes[0], status=User.Status.PENDING)
    client = APIClient()
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {AccessToken.for_user(pending)}")

    assert client.get(URL).status_code == 403
