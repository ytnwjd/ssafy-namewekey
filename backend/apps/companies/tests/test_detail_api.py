"""기업 상세 API와 숨긴 기업의 위키."""

import pytest
from django.utils import timezone
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import AccessToken

from apps.accounts.models import Classroom, User
from apps.companies.models import Company
from apps.wiki.models import WikiDocument
from apps.wiki.services import create_company_wiki

pytestmark = pytest.mark.django_db


def url(pk):
    return f"/api/v1/companies/{pk}/"


def wiki_url(pk):
    return f"/api/v1/wiki-documents/{pk}/"


def make_user(name, **kwargs):
    classroom, _ = Classroom.objects.get_or_create(
        cohort=16, region="대전", class_number=5, defaults={"name": "16기 대전 5반"}
    )
    kwargs.setdefault("classroom", classroom)
    return User.objects.create_user(
        f"{name}@example.com",
        "wekey-test-1234",
        name=name,
        status=User.Status.APPROVED,
        terms_agreed_at=timezone.now(),
        **kwargs,
    )


def client_for(user):
    client = APIClient()
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {AccessToken.for_user(user)}")
    return client


@pytest.fixture
def member():
    return make_user("회원")


@pytest.fixture
def root():
    return make_user("루트", role=User.Role.ROOT)


@pytest.fixture
def company():
    return Company.objects.create(
        name="테스트기업",
        aliases=["테기"],
        industry="IT",
        homepage_url="https://example.com",
    )


def test_detail_returns_company_and_wiki_id(member, company):
    document = create_company_wiki(company)

    response = client_for(member).get(url(company.pk))

    assert response.status_code == 200
    assert response.json()["data"] == {
        "id": company.pk,
        "name": "테스트기업",
        "aliases": ["테기"],
        "industry": "IT",
        "logo_image": "",
        "homepage_url": "https://example.com",
        "is_featured": False,
        "wiki_document_id": document.pk,
    }


def test_detail_creates_wiki_when_missing(member, company):
    response = client_for(member).get(url(company.pk))

    document = WikiDocument.objects.get(company=company)
    assert response.json()["data"]["wiki_document_id"] == document.pk
    # 처음 열어서 만든 위키는 편집으로 치지 않는다
    assert (document.sections.count(), document.edit_count) == (6, 0)


def test_detail_does_not_create_wiki_twice(member, company):
    client = client_for(member)

    first = client.get(url(company.pk)).json()["data"]["wiki_document_id"]
    second = client.get(url(company.pk)).json()["data"]["wiki_document_id"]

    assert first == second
    assert WikiDocument.objects.filter(company=company).count() == 1


@pytest.mark.parametrize("pk", [0, 999999, 2**63])
def test_missing_company_gets_404(member, pk):
    assert client_for(member).get(url(pk)).status_code == 404


def test_hidden_company_and_its_wiki_get_404_for_member(member, company):
    document = create_company_wiki(company)
    company.is_hidden = True
    company.save()
    client = client_for(member)

    assert client.get(url(company.pk)).status_code == 404
    assert client.get(wiki_url(document.pk)).status_code == 404


def test_root_can_see_hidden_company_and_its_wiki(root, company):
    document = create_company_wiki(company)
    company.is_hidden = True
    company.save()
    client = client_for(root)

    assert client.get(url(company.pk)).status_code == 200
    assert client.get(wiki_url(document.pk)).status_code == 200


def test_company_wiki_flags_for_member_and_root(member, root, company):
    document = create_company_wiki(company)

    member_data = client_for(member).get(wiki_url(document.pk)).json()["data"]
    root_data = client_for(root).get(wiki_url(document.pk)).json()["data"]

    # 누구나 기본 섹션 아래에 추가, 삭제 · 순서 변경은 루트만
    assert all(section["can_add_child"] for section in member_data["sections"])
    assert member_data["can_manage_sections"] is False
    assert root_data["can_manage_sections"] is True


def test_anonymous_gets_401(company):
    assert APIClient().get(url(company.pk)).status_code == 401


def test_seed_revision_is_not_shown_as_last_edit(member, company):
    document = create_company_wiki(company)
    client = client_for(member)

    before = client.get(wiki_url(document.pk)).json()["data"]["last_edit"]
    section = document.sections.get(template_key="overview")
    edited = client.patch(
        f"/api/v1/wiki-documents/{document.pk}/sections/{section.pk}/",
        {"heading": section.heading, "body": "새 개요", "version": section.version},
        format="json",
    )
    assert edited.status_code == 200
    after = client.get(wiki_url(document.pk)).json()["data"]["last_edit"]

    # 처음 만든 버전은 사람이 고친 게 아니라서 마지막 수정으로 보이지 않는다
    assert before is None
    assert after["editor"] == {"id": member.pk, "name": "회원"}
