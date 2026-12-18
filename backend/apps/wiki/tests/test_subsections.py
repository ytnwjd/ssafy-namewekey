"""하위 섹션 추가 · 삭제 · 순서 변경 API (개인 위키 취준 현황, 기업 위키 기본 섹션)."""

import pytest
from django.utils import timezone
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import AccessToken

from apps.accounts.models import Classroom, User
from apps.common.models import BannedWord
from apps.companies.models import Company
from apps.wiki.models import WikiDocument, WikiRevision, WikiSection
from apps.wiki.services import SUBSECTION_LIMIT, create_company_wiki, create_personal_wiki

pytestmark = pytest.mark.django_db


def sections_url(document_id):
    return f"/api/v1/wiki-documents/{document_id}/sections/"


def section_url(document_id, section_id):
    return f"/api/v1/wiki-documents/{document_id}/sections/{section_id}/"


def order_url(document_id):
    return f"/api/v1/wiki-documents/{document_id}/sections/order/"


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
def other_class_user():
    other, _ = Classroom.objects.get_or_create(
        cohort=16, region="서울", class_number=1, defaults={"name": "16기 서울 1반"}
    )
    return make_user("다른반", other)


@pytest.fixture
def document(owner):
    return create_personal_wiki(owner)


@pytest.fixture
def job_status(document):
    return document.sections.get(template_key="job_status")


def add(user, document, parent, heading="코테 준비", **extra):
    payload = {"parent_id": parent.pk, "heading": heading, **extra}
    return client_for(user).post(sections_url(document.pk), payload, format="json")


def make_child(parent, heading, sort_order):
    return WikiSection.objects.create(
        document=parent.document,
        parent=parent,
        heading=heading,
        sort_order=sort_order,
        edit_scope=parent.edit_scope,
    )


def error_code(response):
    return response.json()["code"]


# 추가


def test_owner_adds_subsection_at_end_with_first_revision(owner, document, job_status):
    make_child(job_status, "면접 준비", 3)
    before = WikiDocument.objects.get(pk=document.pk)

    response = add(owner, document, job_status, heading="  코테 준비 ", body="백준 골드")

    assert response.status_code == 201
    data = response.json()["data"]
    child = WikiSection.objects.get(pk=data["id"])
    assert data["heading"] == "코테 준비"
    assert data["body"] == "백준 골드"
    assert data["version"] == 1
    assert data["can_edit"] is True
    assert child.parent_id == job_status.pk
    assert child.sort_order == 4
    # 권한은 상위 섹션(취준 현황 = owner)으로 시작한다
    assert child.edit_scope == WikiSection.EditScope.OWNER
    revision = WikiRevision.objects.get(section=child)
    assert (revision.version, revision.summary, revision.editor_id) == (
        1,
        "하위 섹션 추가",
        owner.pk,
    )
    after = WikiDocument.objects.get(pk=document.pk)
    assert after.edit_count == before.edit_count + 1
    assert after.updated_at > before.updated_at


def test_added_subsection_appears_in_document(owner, document, job_status):
    add(owner, document, job_status, heading="포트폴리오")

    sections = client_for(owner).get(f"/api/v1/wiki-documents/{document.pk}/").json()["data"]
    job = next(item for item in sections["sections"] if item["template_key"] == "job_status")
    assert [child["heading"] for child in job["children"]] == ["포트폴리오"]


def test_summary_is_saved_when_given(owner, document, job_status):
    response = add(owner, document, job_status, summary="코테 기록 시작")

    revision = WikiRevision.objects.get(section_id=response.json()["data"]["id"])
    assert revision.summary == "코테 기록 시작"


def test_classmate_cannot_add(classmate, document, job_status):
    response = add(classmate, document, job_status)

    assert response.status_code == 403
    assert error_code(response) == "WIKI_SECTION_FORBIDDEN"
    assert not job_status.children.exists()


@pytest.mark.parametrize("template_key", ["profile", "quotes", "tmi"])
def test_only_job_status_can_have_subsections(owner, document, template_key):
    parent = document.sections.get(template_key=template_key)

    response = add(owner, document, parent)

    assert response.status_code == 400
    assert error_code(response) == "WIKI_SECTION_INVALID"


def test_subsection_cannot_be_parent(owner, document, job_status):
    child = make_child(job_status, "코테", 0)

    response = add(owner, document, child)

    assert response.status_code == 404


def test_parent_of_other_document_gets_404(owner, classmate, document):
    other = create_personal_wiki(classmate).sections.get(template_key="job_status")

    response = add(owner, document, other)

    assert response.status_code == 404


def test_hidden_parent_rejects_subsection(owner, document, job_status):
    job_status.is_hidden = True
    job_status.save()

    response = add(owner, document, job_status)

    assert response.status_code == 403


def test_subsection_limit(owner, document, job_status):
    for number in range(SUBSECTION_LIMIT):
        make_child(job_status, f"하위 {number}", number)

    response = add(owner, document, job_status)

    assert response.status_code == 400
    assert error_code(response) == "WIKI_SUBSECTION_LIMIT"


@pytest.mark.parametrize("field", ["heading", "body", "summary"])
def test_banned_word_blocks_add(owner, document, job_status, field):
    BannedWord.objects.create(word="바보")
    extra = {"heading": "제목", field: "바보 같은 말"}

    response = add(owner, document, job_status, **extra)

    assert response.status_code == 400
    assert error_code(response) == "BANNED_WORD_INCLUDED"
    assert not job_status.children.exists()


@pytest.mark.parametrize(
    "payload",
    [{}, {"heading": ""}, {"heading": "가" * 101}, {"heading": "제목", "parent_id": "x"}],
)
def test_add_validation(owner, document, job_status, payload):
    body = {"parent_id": job_status.pk, **payload}
    if not payload:
        body.pop("parent_id")

    response = client_for(owner).post(sections_url(document.pk), body, format="json")

    assert response.status_code == 400
    assert error_code(response) == "VALIDATION_ERROR"


# 기업 위키: 누구나 기본 섹션 아래에 추가, 삭제 · 순서 변경은 루트만


@pytest.fixture
def company_document():
    company = Company.objects.create(name="테스트기업")
    return create_company_wiki(company)


@pytest.fixture
def root():
    return make_user("루트", role=User.Role.ROOT)


@pytest.mark.parametrize("template_key", ["overview", "talent", "interview"])
def test_anyone_adds_subsection_to_company_wiki(
    classmate, other_class_user, company_document, template_key
):
    parent = company_document.sections.get(template_key=template_key)

    for user in (classmate, other_class_user):
        response = add(user, company_document, parent, heading=f"{user.name} 메모")
        assert response.status_code == 201

    children = parent.children.order_by("sort_order")
    assert [child.heading for child in children] == ["친구 메모", "다른반 메모"]
    # 기업 위키 섹션처럼 누구나 고칠 수 있다
    assert {child.edit_scope for child in children} == {"all"}


def test_company_subsection_cannot_be_parent(classmate, company_document):
    parent = company_document.sections.get(template_key="overview")
    child = make_child(parent, "하위", 0)

    response = add(classmate, company_document, child)

    assert response.status_code == 404


def test_company_hidden_parent_rejects_subsection(classmate, company_document):
    parent = company_document.sections.get(template_key="overview")
    parent.is_hidden = True
    parent.save()

    response = add(classmate, company_document, parent)

    assert response.status_code == 403


def test_member_cannot_delete_or_reorder_company_subsection(classmate, company_document):
    parent = company_document.sections.get(template_key="overview")
    first, second = make_child(parent, "첫째", 0), make_child(parent, "둘째", 1)
    client = client_for(classmate)

    deleted = client.delete(section_url(company_document.pk, first.pk))
    reordered = client.put(
        order_url(company_document.pk), {"section_ids": [second.pk, first.pk]}, format="json"
    )

    assert (deleted.status_code, error_code(deleted)) == (403, "WIKI_SECTION_FORBIDDEN")
    assert (reordered.status_code, error_code(reordered)) == (403, "WIKI_SECTION_FORBIDDEN")
    assert WikiSection.objects.filter(pk=first.pk).exists()


def test_root_deletes_and_reorders_company_subsection(root, company_document):
    parent = company_document.sections.get(template_key="overview")
    first, second, third = (make_child(parent, name, i) for i, name in enumerate("가나다"))
    client = client_for(root)

    deleted = client.delete(section_url(company_document.pk, first.pk))
    reordered = client.put(
        order_url(company_document.pk), {"section_ids": [third.pk, second.pk]}, format="json"
    )

    assert deleted.status_code == 200
    assert reordered.status_code == 200
    assert [c.heading for c in parent.children.order_by("sort_order")] == ["다", "나"]


def test_company_base_section_cannot_be_deleted_even_by_root(root, company_document):
    parent = company_document.sections.get(template_key="overview")

    response = client_for(root).delete(section_url(company_document.pk, parent.pk))

    assert response.status_code == 400


# 삭제


def test_owner_deletes_subsection_with_revisions(owner, document, job_status):
    child_id = add(owner, document, job_status).json()["data"]["id"]

    response = client_for(owner).delete(section_url(document.pk, child_id))

    assert response.status_code == 200
    assert response.json()["data"] is None
    assert not WikiSection.objects.filter(pk=child_id).exists()
    assert not WikiRevision.objects.filter(section_id=child_id).exists()


def test_base_section_cannot_be_deleted(owner, document, job_status):
    response = client_for(owner).delete(section_url(document.pk, job_status.pk))

    assert response.status_code == 400
    assert error_code(response) == "WIKI_SECTION_UNDELETABLE"
    assert WikiSection.objects.filter(pk=job_status.pk).exists()


def test_classmate_cannot_delete(classmate, document, job_status):
    child = make_child(job_status, "코테", 0)

    response = client_for(classmate).delete(section_url(document.pk, child.pk))

    assert response.status_code == 403
    assert WikiSection.objects.filter(pk=child.pk).exists()


@pytest.mark.parametrize("hide", ["self", "parent"])
def test_hidden_section_cannot_be_deleted(owner, document, job_status, hide):
    child = make_child(job_status, "코테", 0)
    target = child if hide == "self" else job_status
    target.is_hidden = True
    target.save()

    response = client_for(owner).delete(section_url(document.pk, child.pk))

    assert response.status_code == 403
    assert WikiSection.objects.filter(pk=child.pk).exists()


def test_delete_missing_section_gets_404(owner, document):
    response = client_for(owner).delete(section_url(document.pk, 999999))

    assert response.status_code == 404


# 순서 변경


def test_owner_reorders_subsections(owner, document, job_status):
    first = make_child(job_status, "코테", 0)
    second = make_child(job_status, "면접", 1)
    third = make_child(job_status, "포트폴리오", 2)
    versions = {item.pk: item.version for item in (first, second, third)}

    response = client_for(owner).put(
        order_url(document.pk), {"section_ids": [third.pk, first.pk, second.pk]}, format="json"
    )

    assert response.status_code == 200
    assert [item["id"] for item in response.json()["data"]] == [third.pk, first.pk, second.pk]
    ordered = job_status.children.order_by("sort_order", "id")
    assert list(ordered.values_list("pk", flat=True)) == [third.pk, first.pk, second.pk]
    # 순서는 내용이 아니라 version · 이력을 바꾸지 않는다
    assert {item.pk: item.version for item in ordered} == versions
    assert not WikiRevision.objects.filter(section__parent=job_status).exists()


def test_reorder_needs_every_child(owner, document, job_status):
    first = make_child(job_status, "코테", 0)
    make_child(job_status, "면접", 1)

    response = client_for(owner).put(
        order_url(document.pk), {"section_ids": [first.pk]}, format="json"
    )

    assert response.status_code == 400
    assert error_code(response) == "WIKI_SECTION_ORDER_INVALID"


def test_reorder_rejects_base_sections(owner, document):
    ids = list(document.sections.values_list("pk", flat=True))

    response = client_for(owner).put(order_url(document.pk), {"section_ids": ids}, format="json")

    assert response.status_code == 400
    assert error_code(response) == "WIKI_SECTION_ORDER_INVALID"


def test_reorder_rejects_other_document_sections(owner, classmate, document, job_status):
    mine = make_child(job_status, "코테", 0)
    other_parent = create_personal_wiki(classmate).sections.get(template_key="job_status")
    theirs = make_child(other_parent, "남의 것", 0)

    response = client_for(owner).put(
        order_url(document.pk), {"section_ids": [mine.pk, theirs.pk]}, format="json"
    )

    assert response.status_code == 400


def test_reorder_rejects_duplicates(owner, document, job_status):
    child = make_child(job_status, "코테", 0)

    response = client_for(owner).put(
        order_url(document.pk), {"section_ids": [child.pk, child.pk]}, format="json"
    )

    assert response.status_code == 400
    assert error_code(response) == "VALIDATION_ERROR"


def test_classmate_cannot_reorder(classmate, document, job_status):
    child = make_child(job_status, "코테", 0)

    response = client_for(classmate).put(
        order_url(document.pk), {"section_ids": [child.pk]}, format="json"
    )

    assert response.status_code == 403
