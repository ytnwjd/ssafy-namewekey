"""기업 목록 API."""

from datetime import timedelta

import pytest
from django.utils import timezone
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import AccessToken

from apps.accounts.models import Classroom, User
from apps.companies.models import Company
from apps.wiki.models import WikiDocument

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


def make_company(name, **kwargs):
    return Company.objects.create(name=name, **kwargs)


def make_wiki(company, edit_count, updated_at):
    document = WikiDocument.objects.create(
        doc_type=WikiDocument.DocType.COMPANY,
        title=company.name,
        company=company,
        edit_count=edit_count,
    )
    # auto_now를 피해서 편집 시각을 정한다
    WikiDocument.objects.filter(pk=document.pk).update(updated_at=updated_at)
    return document


def names(response):
    assert response.status_code == 200, response.json()
    return [row["name"] for row in response.json()["data"]["results"]]


def test_featured_first_then_name_and_hidden_excluded(client):
    make_company("카카오", is_featured=True)
    make_company("네이버", is_featured=True)
    make_company("가나다랩")
    make_company("숨긴회사", is_featured=True, is_hidden=True)

    assert names(client.get(URL)) == ["네이버", "카카오", "가나다랩"]


def test_row_fields_and_wiki_summary(client):
    company = make_company("네이버", aliases=["NAVER"], is_featured=True)
    edited_at = timezone.now() - timedelta(hours=1)
    make_wiki(company, edit_count=3, updated_at=edited_at)
    make_company("카카오", is_featured=True)

    rows = client.get(URL).json()["data"]["results"]

    assert rows[0] == {
        "id": company.pk,
        "name": "네이버",
        "aliases": ["NAVER"],
        "industry": "",
        "logo_image": "",
        "homepage_url": "",
        "is_featured": True,
        "wiki_edit_count": 3,
        "last_edited_at": rows[0]["last_edited_at"],
        "recent_news_count": 0,
    }
    assert rows[0]["last_edited_at"] is not None
    # 위키가 없으면 편집 0 · 시각 null
    assert rows[1]["wiki_edit_count"] == 0
    assert rows[1]["last_edited_at"] is None


def test_wiki_without_edits_has_no_edit_time(client):
    company = make_company("네이버")
    make_wiki(company, edit_count=0, updated_at=timezone.now())

    row = client.get(URL).json()["data"]["results"][0]

    assert row["wiki_edit_count"] == 0
    assert row["last_edited_at"] is None


@pytest.mark.parametrize(
    ("q", "expected"),
    [
        ("네이", ["네이버"]),
        ("naver", ["네이버"]),  # 별칭 · 대소문자 무시
        ("배달의", ["우아한형제들"]),  # 별칭 일부
        ("lgcns", ["LG CNS"]),  # 공백 무시
        ("LG  CNS", ["LG CNS"]),
        ("  카카오  ", ["카카오", "카카오뱅크"]),
        ("%", []),  # LIKE 기호는 글자 그대로
        ("_", []),
        ("", ["LG CNS", "네이버", "우아한형제들", "카카오", "카카오뱅크"]),  # 빈 검색어는 전체
        ("   ", ["LG CNS", "네이버", "우아한형제들", "카카오", "카카오뱅크"]),
    ],
)
def test_search_by_name_and_alias(client, q, expected):
    make_company("네이버", aliases=["NAVER", "네이버클라우드"])
    make_company("우아한형제들", aliases=["배달의민족"])
    make_company("LG CNS")
    make_company("카카오")
    make_company("카카오뱅크", aliases=["KakaoBank"])

    assert names(client.get(URL, {"q": q})) == expected


def test_search_does_not_include_hidden(client):
    make_company("네이버", is_hidden=True)

    assert names(client.get(URL, {"q": "네이버"})) == []


def test_order_by_last_edited(client):
    now = timezone.now()
    old = make_company("가나다랩", is_featured=True)
    recent = make_company("라마바랩")
    make_company("사아자랩", is_featured=True)  # 위키 없음
    make_wiki(old, edit_count=1, updated_at=now - timedelta(days=2))
    make_wiki(recent, edit_count=2, updated_at=now - timedelta(hours=1))

    response = client.get(URL, {"ordering": "-last_edited_at"})

    assert names(response) == ["라마바랩", "가나다랩", "사아자랩"]


def test_pagination(client):
    for index in range(3):
        make_company(f"회사{index}")

    body = client.get(URL, {"page_size": 2}).json()["data"]

    assert body["count"] == 3
    assert len(body["results"]) == 2
    assert body["next"] == "/api/v1/companies/?page=2&page_size=2"


@pytest.mark.parametrize("params", [{"ordering": "id"}, {"page_size": 101}, {"q": "가" * 101}])
def test_invalid_params(client, params):
    response = client.get(URL, params)

    assert response.status_code == 400


def test_requires_approved_user(member):
    assert APIClient().get(URL).status_code == 401

    member.status = User.Status.PENDING
    member.save(update_fields=["status"])
    client = APIClient()
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {AccessToken.for_user(member)}")

    assert client.get(URL).status_code == 403
