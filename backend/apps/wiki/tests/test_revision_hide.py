"""편집 이력 버전 숨김 API."""

import pytest
from django.utils import timezone
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import AccessToken

from apps.accounts.models import Classroom, User
from apps.companies.models import Company
from apps.wiki.models import WikiDocument, WikiRevision, WikiSection
from apps.wiki.services import create_personal_wiki, update_section

pytestmark = pytest.mark.django_db


def hide_url(document_id, revision_id):
    return f"/api/v1/wiki-documents/{document_id}/revisions/{revision_id}/hide/"


def revisions_url(document_id):
    return f"/api/v1/wiki-documents/{document_id}/revisions/"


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


@pytest.fixture
def owner(classroom):
    return make_user("주인", classroom)


@pytest.fixture
def classmate(classroom):
    return make_user("친구", classroom)


@pytest.fixture
def document(owner):
    return create_personal_wiki(owner)


@pytest.fixture
def tmi(document, classmate):
    """친구가 한 번 고친 TMI 섹션 (v1 생성, v2 친구 편집)."""
    section = document.sections.get(template_key="tmi")
    edit(classmate, document, section, "주인은 밤에 라면을 먹는다", summary="폭로")
    return section


def edit(user, document, section, body, summary=""):
    section.refresh_from_db()
    data = {"heading": section.heading, "body": body, "version": section.version}
    return update_section(user, document, section.pk, {**data, "summary": summary})


def error_code(response):
    return response.json()["code"]


def test_owner_hides_old_version(owner, document, tmi):
    edit(owner, document, tmi, "지움")
    target = tmi.revisions.get(version=2)

    response = client_for(owner).post(hide_url(document.pk, target.pk))

    assert response.status_code == 200
    data = response.json()["data"]
    assert data["id"] == target.pk
    assert data["is_hidden"] is True
    assert data["can_hide"] is False
    # 숨긴 버전은 제목 · 편집 요약을 보내지 않는다
    assert data["heading"] is None
    assert data["summary"] is None
    target.refresh_from_db()
    assert target.is_hidden is True
    assert target.hidden_by_id == owner.pk
    # 본문은 지우지 않는다 (숨김 표시만)
    assert target.body == "주인은 밤에 라면을 먹는다"


def test_hidden_version_body_is_masked_in_compare(owner, document, tmi):
    edit(owner, document, tmi, "지움")
    old, new = tmi.revisions.get(version=2), tmi.revisions.get(version=3)
    client_for(owner).post(hide_url(document.pk, old.pk))

    data = (
        client_for(owner)
        .get(f"/api/v1/wiki-documents/{document.pk}/revisions/compare/?from={old.pk}&to={new.pk}")
        .json()["data"]
    )

    assert data["from"]["body"] is None
    assert data["to"]["body"] == "지움"


def test_latest_version_cannot_be_hidden(owner, document, tmi):
    latest = tmi.revisions.get(version=2)

    response = client_for(owner).post(hide_url(document.pk, latest.pk))

    assert response.status_code == 409
    assert error_code(response) == "WIKI_REVISION_LATEST"
    latest.refresh_from_db()
    assert latest.is_hidden is False


def test_hiding_twice_keeps_it_hidden(owner, document, tmi):
    edit(owner, document, tmi, "지움")
    target = tmi.revisions.get(version=2)
    client = client_for(owner)

    client.post(hide_url(document.pk, target.pk))
    response = client.post(hide_url(document.pk, target.pk))

    assert response.status_code == 200
    assert response.json()["data"]["is_hidden"] is True


def test_classmate_cannot_hide(classmate, document, tmi, owner):
    edit(owner, document, tmi, "지움")
    target = tmi.revisions.get(version=2)

    response = client_for(classmate).post(hide_url(document.pk, target.pk))

    assert response.status_code == 403
    assert error_code(response) == "WIKI_REVISION_FORBIDDEN"


def test_root_cannot_hide_personal_wiki_version(document, tmi, owner):
    edit(owner, document, tmi, "지움")
    root = User.objects.create_superuser("root@example.com", "wekey-test-1234", name="루트")

    response = client_for(root).post(hide_url(document.pk, tmi.revisions.get(version=2).pk))

    assert response.status_code == 403


def test_root_hides_company_wiki_version(classmate):
    company = Company.objects.create(name="테스트기업")
    document = WikiDocument.objects.create(
        doc_type=WikiDocument.DocType.COMPANY, title="테스트기업", company=company
    )
    section = WikiSection.objects.create(document=document, heading="개요", edit_scope="all")
    first = WikiRevision.objects.create(
        section=section, document=document, version=1, heading="개요", body="v1"
    )
    edit(classmate, document, section, "v2")
    root = User.objects.create_superuser("root@example.com", "wekey-test-1234", name="루트")

    assert client_for(classmate).post(hide_url(document.pk, first.pk)).status_code == 403
    assert client_for(root).post(hide_url(document.pk, first.pk)).status_code == 200


def test_revision_of_other_document_gets_404(owner, classmate, document):
    other = create_personal_wiki(classmate)
    revision = other.revisions.first()

    response = client_for(owner).post(hide_url(document.pk, revision.pk))

    assert response.status_code == 404


def test_revision_under_hidden_parent_gets_404(owner, document):
    job_status = document.sections.get(template_key="job_status")
    child = WikiSection.objects.create(
        document=document, parent=job_status, heading="코테", edit_scope="owner"
    )
    first = WikiRevision.objects.create(
        section=child, document=document, version=1, heading="코테", body="v1"
    )
    edit(owner, document, child, "v2")
    job_status.is_hidden = True
    job_status.save()

    response = client_for(owner).post(hide_url(document.pk, first.pk))

    assert response.status_code == 404


def test_list_marks_hideable_versions_for_owner_only(owner, classmate, document, tmi):
    edit(owner, document, tmi, "지움")

    def rows(user):
        data = client_for(user).get(revisions_url(document.pk)).json()["data"]["results"]
        return {(row["section_id"], row["version"]): row["can_hide"] for row in data}

    owner_rows = rows(owner)
    # v2는 최신이 아니라 숨길 수 있고, v3(최신)과 다른 섹션의 v1(각자 최신)은 못 숨긴다
    assert owner_rows[(tmi.pk, 2)] is True
    assert owner_rows[(tmi.pk, 1)] is True
    assert owner_rows[(tmi.pk, 3)] is False
    assert sum(owner_rows.values()) == 2
    assert not any(rows(classmate).values())
