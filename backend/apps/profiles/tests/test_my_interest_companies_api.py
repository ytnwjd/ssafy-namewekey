"""관심 기업 저장 API와 내 프로필 조회의 관심 기업."""

from concurrent.futures import ThreadPoolExecutor
from threading import Barrier, BrokenBarrierError

import pytest
from django.db import connection
from django.db.models import RestrictedError
from django.utils import timezone
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import AccessToken

from apps.accounts.models import Classroom, User
from apps.companies.models import Company
from apps.profiles.models import UserInterestCompany
from apps.profiles.serializers import MAX_INTEREST_COMPANIES

pytestmark = pytest.mark.django_db

URL = "/api/v1/users/me/interest-companies/"
PROFILE_URL = "/api/v1/users/me/profile/"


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


def make_company(name, **kwargs):
    return Company.objects.create(name=name, **kwargs)


@pytest.fixture
def user(classroom):
    return make_user("김싸피", classroom)


@pytest.fixture
def companies():
    return [
        make_company("관심가", industry="인터넷"),
        make_company("관심나", industry="게임"),
        make_company("관심다"),
    ]


def put(user, company_ids):
    return client_for(user).put(URL, {"company_ids": company_ids}, format="json")


def interest_ids(data):
    return [item["id"] for item in data["interest_companies"]]


def saved_ids(user):
    return list(
        UserInterestCompany.objects.filter(user=user)
        .order_by("created_at", "pk")
        .values_list("company_id", flat=True)
    )


# 조회


def test_profile_has_empty_interest_companies(user):
    res = client_for(user).get(PROFILE_URL)

    assert res.status_code == 200
    assert res.json()["data"]["interest_companies"] == []


def test_profile_lists_interest_companies_in_added_order(user, companies):
    first, second, _ = companies
    UserInterestCompany.objects.create(user=user, company=second)
    UserInterestCompany.objects.create(user=user, company=first)

    data = client_for(user).get(PROFILE_URL).json()["data"]

    assert data["interest_companies"] == [
        {"id": second.pk, "name": "관심나", "industry": "게임"},
        {"id": first.pk, "name": "관심가", "industry": "인터넷"},
    ]


def test_profile_hides_hidden_company(user, companies):
    first, second, _ = companies
    UserInterestCompany.objects.create(user=user, company=first)
    UserInterestCompany.objects.create(user=user, company=second)
    second.is_hidden = True
    second.save()

    assert interest_ids(client_for(user).get(PROFILE_URL).json()["data"]) == [first.pk]


def test_profile_query_count_does_not_grow(user, companies, django_assert_max_num_queries):
    for company in companies:
        UserInterestCompany.objects.create(user=user, company=company)
    client = client_for(user)

    # 인증 · 사용자 · 희망 직군 · 보유 기술 · 관심 기업. 기업 수만큼 늘지 않는다
    with django_assert_max_num_queries(6):
        assert client.get(PROFILE_URL).status_code == 200


# 저장


def test_put_saves_in_request_order(user, companies):
    first, second, third = companies

    res = put(user, [third.pk, first.pk])

    assert res.status_code == 200
    data = res.json()["data"]
    assert interest_ids(data) == [third.pk, first.pk]
    # 응답은 내 프로필 조회와 같은 모양
    assert data["name"] == "김싸피"
    assert "skills" in data
    assert saved_ids(user) == [third.pk, first.pk]


def test_put_replaces_and_keeps_existing_rows(user, companies):
    first, second, third = companies
    put(user, [first.pk, second.pk])
    kept = UserInterestCompany.objects.get(user=user, company=second)

    res = put(user, [third.pk, second.pk])

    assert res.status_code == 200
    # 있던 기업은 담은 시각을 유지해서 앞에 오고, 새 기업은 뒤에 붙는다
    assert interest_ids(res.json()["data"]) == [second.pk, third.pk]
    assert UserInterestCompany.objects.get(user=user, company=second).pk == kept.pk
    assert saved_ids(user) == [second.pk, third.pk]


def test_put_empty_clears(user, companies):
    put(user, [companies[0].pk])

    res = put(user, [])

    assert res.status_code == 200
    assert res.json()["data"]["interest_companies"] == []
    assert saved_ids(user) == []


def test_put_up_to_limit(user):
    ids = [make_company(f"상한{index}").pk for index in range(MAX_INTEREST_COMPANIES)]

    res = put(user, ids)

    assert res.status_code == 200
    assert interest_ids(res.json()["data"]) == ids


def test_put_keeps_hidden_company(user, companies):
    first, second, third = companies
    put(user, [first.pk, second.pk])
    second.is_hidden = True
    second.save()

    # 화면에는 숨긴 기업이 안 보여서 목록에 없지만 지우지 않는다
    res = put(user, [third.pk])

    assert interest_ids(res.json()["data"]) == [third.pk]
    assert saved_ids(user) == [second.pk, third.pk]


def test_put_does_not_touch_other_users(user, classroom, companies):
    other = make_user("다른사람", classroom)
    put(other, [companies[0].pk])

    put(user, [companies[1].pk])
    put(user, [])

    assert saved_ids(other) == [companies[0].pk]


@pytest.mark.parametrize(
    "body",
    [
        {},
        {"company_ids": None},
        {"company_ids": "1"},
        {"company_ids": ["가"]},
        {"company_ids": [0]},
        {"company_ids": [-1]},
    ],
)
def test_invalid_body(user, companies, body):
    put(user, [companies[0].pk])

    res = client_for(user).put(URL, body, format="json")

    assert res.status_code == 400
    assert res.json()["code"] == "VALIDATION_ERROR"
    assert saved_ids(user) == [companies[0].pk]


def test_duplicated_company_is_rejected(user, companies):
    res = put(user, [companies[0].pk, companies[0].pk])

    assert res.status_code == 400
    assert res.json()["code"] == "VALIDATION_ERROR"
    assert saved_ids(user) == []


def test_unknown_company_is_rejected(user, companies):
    put(user, [companies[0].pk])

    res = put(user, [companies[1].pk, 999999])

    assert res.status_code == 400
    assert res.json()["code"] == "VALIDATION_ERROR"
    # 하나라도 틀리면 아무것도 바뀌지 않는다
    assert saved_ids(user) == [companies[0].pk]


def test_hidden_company_cannot_be_added(user):
    hidden = make_company("숨긴기업", is_hidden=True)

    res = put(user, [hidden.pk])

    assert res.status_code == 400
    assert saved_ids(user) == []


def test_over_limit_is_rejected(user):
    ids = [make_company(f"초과{index}").pk for index in range(MAX_INTEREST_COMPANIES + 1)]

    res = put(user, ids)

    assert res.status_code == 400
    assert res.json()["code"] == "VALIDATION_ERROR"
    assert saved_ids(user) == []


# 권한


@pytest.mark.parametrize("status", [User.Status.PENDING, User.Status.REJECTED])
def test_unapproved_user_is_forbidden(classroom, companies, status):
    user = make_user("대기", classroom, status=status)

    assert put(user, [companies[0].pk]).status_code == 403
    assert saved_ids(user) == []


def test_login_required(companies):
    res = APIClient().put(URL, {"company_ids": [companies[0].pk]}, format="json")

    assert res.status_code == 401


def test_only_put_is_allowed(user):
    assert client_for(user).get(URL).status_code == 405


# 삭제 규칙


def test_deleting_user_deletes_interests(user, companies):
    put(user, [companies[0].pk])

    user.delete()

    assert not UserInterestCompany.objects.exists()


def test_company_with_interest_cannot_be_deleted(user, companies):
    put(user, [companies[0].pk])

    with pytest.raises(RestrictedError):
        companies[0].delete()


# 동시성


@pytest.mark.django_db(transaction=True, serialized_rollback=True)
def test_concurrent_puts_run_one_by_one(user, companies, monkeypatch):
    """같은 사람이 동시에 두 번 저장해도 둘 다 200, 결과는 한 요청의 값이다.

    새 기업을 넣기 직전에 두 요청이 만나도록 기다리게 한다. 잠금이 있으면 뒤 요청은
    사용자 행에서 기다리므로 만나지 못하고 1초 뒤 앞 요청이 먼저 끝난다.
    잠금이 없으면 두 요청이 같은 기업을 넣다가 유니크에 걸려 500이 난다.
    """
    barrier = Barrier(2)
    bulk_create = UserInterestCompany.objects.bulk_create

    def meet_then_create(*args, **kwargs):
        try:
            barrier.wait(timeout=1)
        except BrokenBarrierError:
            pass
        return bulk_create(*args, **kwargs)

    monkeypatch.setattr(UserInterestCompany.objects, "bulk_create", meet_then_create)

    first, second, third = companies

    def request(ids):
        try:
            return put(user, ids).status_code
        finally:
            connection.close()

    requests = [[first.pk, second.pk], [second.pk, third.pk]]
    with ThreadPoolExecutor(2) as pool:
        results = list(pool.map(request, requests))

    assert results == [200, 200]
    # 뒤 요청이 앞 요청의 결과를 보고 바꾸므로 담긴 기업은 한 요청의 목록과 같다
    assert set(saved_ids(user)) in [set(ids) for ids in requests]
