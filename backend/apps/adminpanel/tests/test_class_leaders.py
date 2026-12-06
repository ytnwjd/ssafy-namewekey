"""반장 지정 · 해제 API."""

from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import pytest
from django.db import connection
from django.utils import timezone
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import AccessToken

from apps.accounts.models import Classroom, User

pytestmark = pytest.mark.django_db


def make_user(name, **kwargs):
    kwargs.setdefault("status", User.Status.APPROVED)
    kwargs.setdefault("terms_agreed_at", timezone.now())
    return User.objects.create_user(f"{name}@example.com", "wekey-test-1234", name=name, **kwargs)


def client_for(user):
    client = APIClient()
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {AccessToken.for_user(user)}")
    return client


def members_url(classroom):
    return f"/api/v1/admin/classes/{classroom.id}/members/"


def set_role(user, classroom, target, role):
    return client_for(user).patch(
        f"{members_url(classroom)}{target.id}/", {"role": role}, format="json"
    )


def make_users():
    mine, _ = Classroom.objects.get_or_create(
        cohort=16, region="대전", class_number=5, defaults={"name": "16기 대전 5반"}
    )
    other = Classroom.objects.create(name="다른 반", cohort=16, region="서울", class_number=1)
    return {
        "mine": mine,
        "other": other,
        "root": make_user("root", role=User.Role.ROOT),
        "leader": make_user("반장", role=User.Role.LEADER, classroom=mine),
        "가나": make_user("가나", classroom=mine),
        "다라": make_user("다라", classroom=mine),
        "마바": make_user("마바", classroom=mine),
        "pending": make_user("대기", classroom=mine, status=User.Status.PENDING),
        "inactive": make_user("정지", classroom=mine, is_active=False),
        "outsider": make_user("다른반", classroom=other),
    }


@pytest.fixture
def users():
    return make_users()


def test_lists_approved_members_leaders_first(users):
    body = client_for(users["root"]).get(members_url(users["mine"])).json()
    rows = body["data"]

    assert [row["name"] for row in rows] == ["반장", "가나", "다라", "마바"]
    first = rows[0]
    first.pop("created_at")
    assert first == {
        "id": users["leader"].id,
        "name": "반장",
        "email": "반장@example.com",
        "role": "leader",
    }


@pytest.mark.parametrize("who", ["leader", "가나"])
def test_only_root_can_use(users, who):
    client = client_for(users[who])

    assert client.get(members_url(users["mine"])).status_code == 403
    assert set_role(users[who], users["mine"], users["가나"], "leader").status_code == 403


def test_unknown_class_is_404(users):
    missing = Classroom(id=99999)

    assert client_for(users["root"]).get(members_url(missing)).status_code == 404
    assert set_role(users["root"], missing, users["가나"], "leader").status_code == 404


def test_root_assigns_and_removes_leader(users):
    response = set_role(users["root"], users["mine"], users["가나"], "leader")

    assert response.status_code == 200
    assert response.json()["data"]["role"] == "leader"
    users["가나"].refresh_from_db()
    assert users["가나"].role == User.Role.LEADER

    response = set_role(users["root"], users["mine"], users["leader"], "member")

    assert response.json()["data"]["role"] == "member"
    users["leader"].refresh_from_db()
    assert users["leader"].role == User.Role.MEMBER


def test_third_leader_is_409(users):
    set_role(users["root"], users["mine"], users["가나"], "leader")

    response = set_role(users["root"], users["mine"], users["다라"], "leader")

    assert response.status_code == 409
    assert response.json()["code"] == "CLASS_LEADER_LIMIT"
    users["다라"].refresh_from_db()
    assert users["다라"].role == User.Role.MEMBER


def test_setting_same_role_again_is_ok_at_limit(users):
    set_role(users["root"], users["mine"], users["가나"], "leader")

    response = set_role(users["root"], users["mine"], users["가나"], "leader")

    assert response.status_code == 200


@pytest.mark.parametrize("who", ["pending", "inactive", "outsider", "root"])
def test_non_member_of_class_is_404(users, who):
    response = set_role(users["root"], users["mine"], users[who], "leader")

    assert response.status_code == 404
    users[who].refresh_from_db()
    assert users[who].role != User.Role.LEADER


def test_root_role_is_not_a_choice(users):
    response = set_role(users["root"], users["mine"], users["가나"], "root")

    assert response.status_code == 400
    users["가나"].refresh_from_db()
    assert users["가나"].role == User.Role.MEMBER


@pytest.mark.django_db(transaction=True, serialized_rollback=True)
def test_concurrent_assignments_do_not_exceed_limit():
    users = make_users()
    targets = [users["가나"], users["다라"], users["마바"]]
    barrier = Barrier(len(targets))

    def run(target):
        """모두 준비되면 동시에 지정한다."""
        try:
            barrier.wait(timeout=10)
            return set_role(users["root"], users["mine"], target, "leader").status_code
        finally:
            connection.close()

    with ThreadPoolExecutor(len(targets)) as pool:
        statuses = list(pool.map(run, targets))

    # 원래 반장 1명 + 1명만 더 지정된다
    assert sorted(statuses) == [200, 409, 409]
    assert User.objects.filter(classroom=users["mine"], role=User.Role.LEADER).count() == 2
