"""가입 승인 · 거절 API 테스트."""

from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import pytest
from django.db import connection
from django.utils import timezone
from drf_spectacular.generators import SchemaGenerator
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import AccessToken

from apps.accounts.models import Classroom, User

pytestmark = pytest.mark.django_db

LIST = "/api/v1/admin/signup-requests/"
APPROVE = {"decision": "approve"}
REJECT = {"decision": "reject", "rejected_reason": "반이 명단과 달라요."}


def make_user(name, **kwargs):
    """필수 값을 채운 사용자를 만든다. 이름으로 이메일을 정한다."""
    kwargs.setdefault("status", User.Status.APPROVED)
    kwargs.setdefault("terms_agreed_at", timezone.now())
    return User.objects.create_user(f"{name}@example.com", "wekey-test-1234", name=name, **kwargs)


def client_for(user):
    """access 토큰을 붙인 클라이언트를 만든다."""
    client = APIClient()
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {AccessToken.for_user(user)}")
    return client


def decide(user, target, data=APPROVE):
    """user가 target의 가입 신청을 처리한다."""
    return client_for(user).post(f"{LIST}{target.pk}/decision/", data)


def names(user, query=""):
    """user가 보는 대기 목록의 이름."""
    results = client_for(user).get(LIST + query).json()["data"]["results"]
    return [row["name"] for row in results]


def make_users():
    """반 두 개와 관리자, 대기 중인 신청자를 만든다."""
    mine, _ = Classroom.objects.get_or_create(
        cohort=16, region="대전", class_number=5, defaults={"name": "16기 대전 5반"}
    )
    other = Classroom.objects.create(name="다른 반", cohort=16, region="서울", class_number=1)
    pending = User.Status.PENDING
    return {
        "root": make_user("root", role=User.Role.ROOT),
        "leader": make_user("leader", role=User.Role.LEADER, classroom=mine),
        "vice": make_user("vice", role=User.Role.LEADER, classroom=mine),
        "member": make_user("member", classroom=mine),
        "mine": make_user("mine", status=pending, classroom=mine),
        "other": make_user("other", status=pending, classroom=other),
        "no_class": make_user("no_class", status=pending),
    }


@pytest.fixture
def users():
    """반 두 개와 관리자, 대기 중인 신청자."""
    return make_users()


# 목록


def test_list_fields(users):
    User.objects.filter(pk=users["mine"].pk).update(is_demo_consented=True)
    body = client_for(users["leader"]).get(LIST).json()
    created_at = body["data"]["results"][0].pop("created_at")
    assert body["data"] == {
        "count": 1,
        "next": None,
        "previous": None,
        "results": [
            {
                "id": users["mine"].pk,
                "name": "mine",
                "email": "mine@example.com",
                "is_demo_consented": True,
                "class": {"id": users["mine"].classroom_id, "name": "16기 대전 5반"},
            }
        ],
    }
    assert created_at.endswith("+09:00")


def test_leader_sees_own_class_only(users):
    assert names(users["leader"]) == ["mine"]
    assert names(users["leader"], f"?class_id={users['other'].classroom_id}") == ["mine"]


def test_root_sees_all_newest_first_and_can_filter(users):
    assert names(users["root"]) == ["no_class", "other", "mine"]
    assert names(users["root"], f"?class_id={users['other'].classroom_id}") == ["other"]


@pytest.mark.parametrize(
    "values", [{"status": "approved"}, {"status": "rejected"}, {"is_active": False}]
)
def test_list_hides_reviewed_and_suspended(users, values):
    User.objects.filter(pk=users["mine"].pk).update(**values)
    assert names(users["leader"]) == []


def test_list_is_paginated(users):
    data = client_for(users["root"]).get(f"{LIST}?page_size=2").json()["data"]
    assert data["count"] == 3
    assert len(data["results"]) == 2
    assert data["next"] == f"{LIST}?page=2&page_size=2"


def test_list_query_count_does_not_grow(users, django_assert_num_queries):
    client = client_for(users["root"])
    with django_assert_num_queries(3):  # 인증 · 개수 · 목록
        client.get(LIST)


# 승인 · 거절


@pytest.mark.parametrize("reviewer", ["leader", "vice", "root"])
def test_approve(users, reviewer):
    target = users["mine"]
    before = target.updated_at
    response = decide(users[reviewer], target, {**APPROVE, "rejected_reason": "무시되는 값"})
    target.refresh_from_db()
    assert response.status_code == 200
    data = response.json()["data"]
    assert set(data) == {"id", "status", "reviewed_at"}
    assert (data["id"], data["status"]) == (target.pk, "approved")
    assert data["reviewed_at"] is not None
    assert target.status == User.Status.APPROVED
    assert target.rejected_reason == ""
    assert target.reviewed_by == users[reviewer]
    assert target.reviewed_at is not None
    assert target.updated_at > before
    assert target.role == User.Role.MEMBER
    assert names(users["leader"]) == []


def test_reject(users):
    target = users["mine"]
    response = decide(
        users["leader"], target, {**REJECT, "rejected_reason": "  반이 명단과 달라요. "}
    )
    target.refresh_from_db()
    assert response.status_code == 200
    assert response.json()["data"]["status"] == "rejected"
    assert target.status == User.Status.REJECTED
    assert target.rejected_reason == "반이 명단과 달라요."
    assert target.reviewed_by == users["leader"]


def test_result_reaches_applicant(users):
    client = client_for(users["mine"])
    decide(users["leader"], users["mine"], REJECT)
    assert client.get("/api/v1/auth/status/").json()["data"] == {
        "status": "rejected",
        "rejected_reason": REJECT["rejected_reason"],
    }


@pytest.mark.parametrize("target", ["other", "no_class"])
def test_root_handles_any_class(users, target):
    assert decide(users["root"], users[target]).status_code == 200


@pytest.mark.parametrize(
    ("data", "field"),
    [
        ({}, "decision"),
        ({"decision": "pending"}, "decision"),
        ({"decision": "reject"}, "rejected_reason"),
        ({"decision": "reject", "rejected_reason": "  "}, "rejected_reason"),
        ({"decision": "reject", "rejected_reason": "가" * 201}, "rejected_reason"),
        ({"decision": "reject", "rejected_reason": None}, "rejected_reason"),
    ],
)
def test_invalid_decision(users, data, field):
    response = decide(users["leader"], users["mine"], data)
    assert response.status_code == 400
    assert list(response.json()["details"]) == [field]
    users["mine"].refresh_from_db()
    assert users["mine"].status == User.Status.PENDING


def test_reason_can_be_200_characters(users):
    data = {"decision": "reject", "rejected_reason": "가" * 200}
    assert decide(users["leader"], users["mine"], data).status_code == 200


@pytest.mark.parametrize("second", [APPROVE, REJECT])
@pytest.mark.parametrize("first", [APPROVE, REJECT])
def test_reviewed_request_cannot_be_changed(users, first, second):
    decide(users["leader"], users["mine"], first)
    users["mine"].refresh_from_db()
    status = users["mine"].status
    response = decide(users["root"], users["mine"], second)
    assert response.status_code == 409
    assert response.json()["code"] == "SIGNUP_ALREADY_REVIEWED"
    users["mine"].refresh_from_db()
    assert (users["mine"].status, users["mine"].reviewed_by) == (status, users["leader"])


# 권한


@pytest.mark.parametrize("target", ["other", "no_class"])
def test_leader_cannot_handle_other_class(users, target):
    response = decide(users["leader"], users[target])
    assert response.status_code == 404
    users[target].refresh_from_db()
    assert users[target].status == User.Status.PENDING


@pytest.mark.parametrize("target_pk", [0, 2**63 - 1, 2**63, 10**30])
def test_unknown_request(users, target_pk):
    response = client_for(users["root"]).post(f"{LIST}{target_pk}/decision/", APPROVE)
    assert response.status_code == 404
    assert response.json()["code"] == "NOT_FOUND"


def test_suspended_request_is_not_found(users):
    User.objects.filter(pk=users["mine"].pk).update(is_active=False)
    assert decide(users["leader"], users["mine"]).status_code == 404


@pytest.mark.parametrize(
    ("values", "code"),
    [
        ({}, "PERMISSION_DENIED"),
        ({"role": "leader", "classroom": None}, "PERMISSION_DENIED"),
        ({"role": "leader", "status": "pending"}, "ACCOUNT_NOT_APPROVED"),
        ({"role": "root", "status": "rejected"}, "ACCOUNT_NOT_APPROVED"),
    ],
)
def test_only_approved_admin(users, values, code):
    member = users["member"]
    User.objects.filter(pk=member.pk).update(**values)
    for response in (client_for(member).get(LIST), decide(member, users["mine"])):
        assert response.status_code == 403
        assert response.json()["code"] == code


def test_applicant_cannot_approve_self(users):
    assert decide(users["mine"], users["mine"]).status_code == 403


def test_login_is_required(users):
    client = APIClient()
    assert client.get(LIST).status_code == 401
    assert client.post(f"{LIST}{users['mine'].pk}/decision/", APPROVE).status_code == 401


# 동시 처리 · 문서


@pytest.mark.django_db(transaction=True, serialized_rollback=True)
def test_only_first_of_concurrent_decisions_is_saved():
    users = make_users()
    target = users["mine"]
    jobs = [(users["leader"], APPROVE), (users["vice"], REJECT)] * 2
    barrier = Barrier(len(jobs))

    def run(job):
        """모두 준비되면 동시에 처리한다."""
        try:
            barrier.wait(timeout=10)
            return decide(job[0], target, job[1]).status_code
        finally:
            connection.close()

    with ThreadPoolExecutor(len(jobs)) as pool:
        statuses = list(pool.map(run, jobs))

    assert sorted(statuses) == [200, 409, 409, 409]
    target.refresh_from_db()
    reviewer, data = jobs[statuses.index(200)]
    expected = "approved" if data is APPROVE else "rejected"
    assert (target.status, target.reviewed_by) == (expected, reviewer)


def test_schema():
    paths = SchemaGenerator().get_schema(request=None, public=True)["paths"]
    listing = paths[LIST]["get"]
    decision = paths[f"{LIST}{{id}}/decision/"]["post"]
    assert {"class_id", "page", "page_size"} == {p["name"] for p in listing["parameters"]}
    assert {"200", "400", "401", "403", "404", "409"} <= set(decision["responses"])
