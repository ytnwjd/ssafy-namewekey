"""기업 추가 API."""

from unittest import mock

import pytest
from django.utils import timezone
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import AccessToken

from apps.accounts.models import Classroom, User
from apps.common.models import BannedWord
from apps.companies import services
from apps.companies.models import Company
from apps.wiki.models import WikiDocument, WikiRevision, WikiSection
from apps.wiki.services import COMPANY_SECTIONS, create_company_wiki

pytestmark = pytest.mark.django_db

URL = "/api/v1/companies/"


@pytest.fixture
def member():
    classroom, _ = Classroom.objects.get_or_create(
        cohort=16, region="대전", class_number=5, defaults={"name": "16기 대전 5반"}
    )
    return User.objects.create_user(
        "member@example.com",
        "wekey-test-1234",
        name="회원",
        classroom=classroom,
        status=User.Status.APPROVED,
        terms_agreed_at=timezone.now(),
    )


@pytest.fixture
def client(member):
    client = APIClient()
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {AccessToken.for_user(member)}")
    return client


@pytest.fixture(autouse=True)
def _no_seed():
    """시드 마이그레이션이 넣은 기업이 있어도 테스트마다 비우고 시작한다."""
    Company.objects.all().delete()


def error(response, status):
    assert response.status_code == status, response.json()
    return response.json()


def test_create_company_with_wiki(client, member):
    response = client.post(
        URL,
        {
            "name": "  우리  회사 ",
            "aliases": ["Woori", " woori ", "우리회사", ""],
            "industry": " IT ",
        },
        format="json",
    )

    assert response.status_code == 201, response.json()
    company = Company.objects.get()
    document = company.wiki_document
    assert response.json()["data"] == {
        "id": company.pk,
        "name": "우리 회사",
        # 대소문자 · 공백만 다른 별칭과 이름과 같은 별칭 · 빈 별칭은 뺀다
        "aliases": ["Woori"],
        "industry": "IT",
        "logo_image": "",
        "homepage_url": "",
        "is_featured": False,
        "wiki_document_id": document.pk,
    }
    assert company.created_by == member
    assert document.doc_type == WikiDocument.DocType.COMPANY
    assert document.title == "우리 회사"
    assert document.classroom_id is None
    assert document.edit_count == 0

    sections = list(document.sections.order_by("sort_order"))
    assert [(s.template_key, s.heading) for s in sections] == list(COMPANY_SECTIONS)
    assert {s.edit_scope for s in sections} == {WikiSection.EditScope.ALL}
    revisions = WikiRevision.objects.filter(document=document)
    assert revisions.count() == len(COMPANY_SECTIONS)
    assert {r.editor_id for r in revisions} == {member.pk}


def test_created_company_shows_in_list(client):
    client.post(URL, {"name": "새회사"}, format="json")

    rows = client.get(URL).json()["data"]["results"]

    assert [(row["name"], row["is_featured"], row["wiki_edit_count"]) for row in rows] == [
        ("새회사", False, 0)
    ]


@pytest.mark.parametrize(
    "payload",
    [
        {"name": "NAVER"},  # 기존 이름 대소문자만 다름
        {"name": "네 이 버"},  # 공백만 다름
        {"name": "네이버클라우드"},  # 기존 별칭
        {"name": "새회사", "aliases": ["naver"]},  # 새 별칭이 기존 이름
        {"name": "새회사", "aliases": ["네이버 클라우드"]},  # 새 별칭이 기존 별칭
    ],
)
def test_duplicate_returns_candidates(client, payload):
    naver = Company.objects.create(name="네이버", aliases=["Naver", "네이버클라우드"])
    Company.objects.create(name="카카오")

    body = error(client.post(URL, payload, format="json"), 409)

    assert body["code"] == "COMPANY_DUPLICATED"
    assert body["details"]["candidates"] == [
        {"id": naver.pk, "name": "네이버", "aliases": ["Naver", "네이버클라우드"]}
    ]
    assert Company.objects.count() == 2


def test_duplicate_of_hidden_company_has_no_candidates(client):
    Company.objects.create(name="숨긴회사", is_hidden=True)

    body = error(client.post(URL, {"name": "숨긴 회사"}, format="json"), 409)

    assert body["code"] == "COMPANY_DUPLICATED"
    assert body["details"]["candidates"] == []


def test_wiki_failure_is_not_reported_as_duplicate(client):
    """위키를 만들다 DB 오류가 나면 기업 중복(409)이 아니라 서버 오류이고, 기업도 남지 않는다."""
    from django.db import IntegrityError

    client.raise_request_exception = False
    with mock.patch.object(services, "create_company_wiki", side_effect=IntegrityError("wiki")):
        response = client.post(URL, {"name": "위키실패회사"}, format="json")

    assert response.status_code == 500
    assert not Company.objects.filter(name="위키실패회사").exists()


def test_similar_search_accepts_full_name_length(client):
    """기업 이름(100자)을 그대로 비슷한 기업 검색에 넣어도 400이 아니다."""
    name = "가" * 100

    assert client.post(URL, {"name": name}, format="json").status_code == 201
    response = client.get(URL, {"q": name})
    assert response.status_code == 200
    assert [item["name"] for item in response.json()["data"]["results"]] == [name]


def test_race_on_save_returns_duplicated(client):
    """검사를 통과했는데 저장 직전에 다른 요청이 같은 이름을 넣은 경우."""
    Company.objects.create(name="동시회사")
    real = services.find_duplicates
    calls = []

    def first_check_misses(*args):
        calls.append(args)
        return Company.objects.none() if len(calls) == 1 else real(*args)

    with mock.patch.object(services, "find_duplicates", side_effect=first_check_misses):
        body = error(client.post(URL, {"name": "동시회사"}, format="json"), 409)

    assert body["code"] == "COMPANY_DUPLICATED"
    assert [c["name"] for c in body["details"]["candidates"]] == ["동시회사"]
    assert len(calls) == 2
    assert not WikiDocument.objects.exists()


@pytest.mark.parametrize(
    "payload",
    [
        {},
        {"name": "   "},
        {"name": "!!"},  # 글자가 없다
        {"name": "가" * 101},
        {"name": "회사", "aliases": ["가" * 51]},
        {"name": "회사", "aliases": [f"별칭{i}" for i in range(11)]},
        {"name": "회사", "industry": "가" * 31},
    ],
)
def test_invalid_payload(client, payload):
    body = error(client.post(URL, payload, format="json"), 400)

    assert body["code"] == "VALIDATION_ERROR"
    assert not Company.objects.exists()


def test_banned_word(client):
    BannedWord.objects.create(word="나쁜말")

    body = error(client.post(URL, {"name": "회사", "aliases": ["나쁜 말"]}, format="json"), 400)

    assert body["code"] == "BANNED_WORD_INCLUDED"
    assert not Company.objects.exists()


def test_requires_approved_user(member):
    assert APIClient().post(URL, {"name": "회사"}, format="json").status_code == 401

    member.status = User.Status.PENDING
    member.save(update_fields=["status"])
    client = APIClient()
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {AccessToken.for_user(member)}")

    assert client.post(URL, {"name": "회사"}, format="json").status_code == 403
    assert not Company.objects.exists()


def test_create_company_wiki_is_idempotent_without_user():
    """시드 기업은 처음 열 때 편집자 없이 만든다. 두 번 불러도 하나만."""
    company = Company.objects.create(name="네이버")

    first = create_company_wiki(company)
    second = create_company_wiki(company)

    assert first == second
    assert first.sections.count() == len(COMPANY_SECTIONS)
    assert set(WikiRevision.objects.values_list("editor_id", flat=True)) == {None}
