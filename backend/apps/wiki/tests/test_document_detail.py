"""위키 문서 조회 API."""

import pytest
from django.utils import timezone
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import AccessToken

from apps.accounts.models import Classroom, User
from apps.companies.models import Company
from apps.profiles.models import JobRole, Skill, UserDesiredRole, UserSkill
from apps.wiki.models import WikiDocument, WikiRevision, WikiSection
from apps.wiki.services import create_personal_wiki

pytestmark = pytest.mark.django_db


def url(pk):
    return f"/api/v1/wiki-documents/{pk}/"


@pytest.fixture
def classroom():
    classroom, _ = Classroom.objects.get_or_create(
        cohort=16, region="대전", class_number=5, defaults={"name": "16기 대전 5반"}
    )
    return classroom


@pytest.fixture
def other_classroom():
    return Classroom.objects.create(cohort=16, region="서울", class_number=1, name="16기 서울 1반")


def make_user(name, classroom=None, **kwargs):
    kwargs.setdefault("terms_agreed_at", timezone.now())
    kwargs.setdefault("status", User.Status.APPROVED)
    return User.objects.create_user(
        f"{name}@example.com", "wekey-test-1234", name=name, classroom=classroom, **kwargs
    )


def make_root():
    return User.objects.create_superuser("root@example.com", "wekey-test-1234", name="루트")


def client_for(user):
    client = APIClient()
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {AccessToken.for_user(user)}")
    return client


@pytest.fixture
def owner(classroom):
    return make_user("주인", classroom, headline="백엔드 개발자를 꿈꿔요")


@pytest.fixture
def document(owner):
    return create_personal_wiki(owner)


def section(document, template_key):
    return document.sections.get(template_key=template_key)


# 응답 모양


def test_personal_wiki_response(owner, document):
    roles = list(JobRole.objects.order_by("sort_order", "id")[:2])
    UserDesiredRole.objects.create(user=owner, job_role=roles[1], priority=1)
    UserDesiredRole.objects.create(user=owner, job_role=roles[0], priority=2)
    django = Skill.objects.create(slug="django", name="Django", category="backend")
    vue = Skill.objects.create(slug="vue", name="Vue", category="frontend")
    kafka = Skill.objects.create(slug="kafka", name="Kafka", category="messaging")
    UserSkill.objects.create(user=owner, skill=vue, level=1)
    UserSkill.objects.create(user=owner, skill=django, level=2)
    UserSkill.objects.create(user=owner, skill=kafka, level=0)

    data = client_for(owner).get(url(document.pk)).json()["data"]

    assert (data["id"], data["doc_type"], data["title"]) == (document.pk, "personal", "주인")
    assert data["company"] is None
    assert data["owner"] == {
        "id": owner.pk,
        "name": "주인",
        "headline": "백엔드 개발자를 꿈꿔요",
        "profile_image": "",
        "github_url": "",
        "desired_roles": [
            {"slug": roles[1].slug, "name": roles[1].name},
            {"slug": roles[0].slug, "name": roles[0].name},
        ],
        # 경험 없음(0)은 빼고 숙련도 높은 순
        "skills": [
            {"slug": "django", "name": "Django", "level": 2},
            {"slug": "vue", "name": "Vue", "level": 1},
        ],
    }
    assert data["last_edit"]["editor"] == {"id": owner.pk, "name": "주인"}
    assert [s["template_key"] for s in data["sections"]] == [
        "profile",
        "job_status",
        "quotes",
        "tmi",
    ]
    first = data["sections"][0]
    assert set(first) == {
        "id",
        "template_key",
        "heading",
        "body",
        "version",
        "edit_scope",
        "is_hidden",
        "can_edit",
        "updated_at",
        "last_edited_by",
        "can_add_child",
        "children",
    }
    assert (first["heading"], first["body"], first["version"], first["children"]) == (
        "프로필",
        "",
        1,
        [],
    )


def test_children_are_nested_under_parent(owner, document):
    job_status = section(document, "job_status")
    for order, heading in [(1, "면접 준비"), (0, "코테 준비")]:
        WikiSection.objects.create(
            document=document,
            parent=job_status,
            heading=heading,
            sort_order=order,
            edit_scope=WikiSection.EditScope.OWNER,
        )

    data = client_for(owner).get(url(document.pk)).json()["data"]

    assert len(data["sections"]) == 4
    parent = next(s for s in data["sections"] if s["template_key"] == "job_status")
    assert [child["heading"] for child in parent["children"]] == ["코테 준비", "면접 준비"]
    assert "children" not in parent["children"][0]


def test_hidden_section_has_no_body(owner, document):
    tmi = section(document, "tmi")
    tmi.body = "숨길 내용"
    tmi.is_hidden = True
    tmi.save()

    data = client_for(owner).get(url(document.pk)).json()["data"]

    hidden = next(s for s in data["sections"] if s["template_key"] == "tmi")
    assert (hidden["is_hidden"], hidden["body"]) == (True, None)


def test_children_of_hidden_parent_are_not_sent(owner, document):
    job_status = section(document, "job_status")
    WikiSection.objects.create(
        document=document,
        parent=job_status,
        heading="공개 하위",
        body="상위를 숨기면 같이 안 보여야 한다",
        edit_scope=WikiSection.EditScope.OWNER,
    )
    job_status.is_hidden = True
    job_status.save()

    data = client_for(owner).get(url(document.pk)).json()["data"]

    parent = next(s for s in data["sections"] if s["template_key"] == "job_status")
    assert (parent["body"], parent["children"]) == (None, [])


def test_last_edit_is_latest_revision(classroom, owner, document):
    editor = make_user("친구", classroom)
    quotes = section(document, "quotes")
    WikiRevision.objects.create(
        section=quotes, document=document, version=2, heading="어록", body="명언", editor=editor
    )

    data = client_for(owner).get(url(document.pk)).json()["data"]

    assert data["last_edit"]["editor"] == {"id": editor.pk, "name": "친구"}


def test_last_edit_editor_is_null_after_withdrawal(classroom, owner, document):
    editor = make_user("탈퇴", classroom)
    WikiRevision.objects.create(
        section=section(document, "tmi"),
        document=document,
        version=2,
        heading="TMI",
        body="",
        editor=editor,
    )
    editor.delete()

    data = client_for(owner).get(url(document.pk)).json()["data"]

    assert data["last_edit"]["editor"] is None


# 편집 가능 여부


def can_edit_map(user, document):
    data = client_for(user).get(url(document.pk)).json()["data"]
    return {s["template_key"]: s["can_edit"] for s in data["sections"]}


def test_owner_can_edit_every_default_section(owner, document):
    assert can_edit_map(owner, document) == {
        "profile": True,
        "job_status": True,
        "quotes": True,
        "tmi": True,
    }


def test_classmate_cannot_edit_owner_only_section(classroom, document):
    classmate = make_user("친구", classroom)
    assert can_edit_map(classmate, document) == {
        "profile": True,
        "job_status": False,
        "quotes": True,
        "tmi": True,
    }


def test_root_can_view_but_not_edit_class_sections(document):
    assert set(can_edit_map(make_root(), document).values()) == {False}


def test_all_scope_section_is_editable_by_anyone_approved(classroom, document):
    tmi = section(document, "tmi")
    tmi.edit_scope = WikiSection.EditScope.ALL
    tmi.save()
    assert can_edit_map(make_root(), document)["tmi"] is True


# 볼 수 있는 사람


def test_other_class_gets_404(other_classroom, document):
    stranger = make_user("남", other_classroom)
    response = client_for(stranger).get(url(document.pk))
    assert response.status_code == 404
    assert response.json()["code"] == "NOT_FOUND"


def test_user_without_class_cannot_view_wiki_without_class():
    # 반이 없는 사용자끼리 classroom_id None으로 같은 반이 되지 않아야 한다
    owner = make_user("반없는주인")
    document = WikiDocument.objects.create(
        doc_type=WikiDocument.DocType.PERSONAL, title="반없는주인", owner=owner
    )
    other = make_user("반없는사람")

    assert client_for(other).get(url(document.pk)).status_code == 404


@pytest.mark.parametrize("pk", [999999, 2**63])
def test_missing_document_gets_404(owner, pk):
    assert client_for(owner).get(url(pk)).status_code == 404


def test_deleted_document_gets_404(owner, document):
    document.deleted_at = timezone.now()
    document.save()
    assert client_for(owner).get(url(document.pk)).status_code == 404


def test_hidden_document_is_visible_only_to_owner_and_root(classroom, owner, document):
    document.is_hidden = True
    document.save()

    assert client_for(make_user("친구", classroom)).get(url(document.pk)).status_code == 404
    assert client_for(owner).get(url(document.pk)).status_code == 200
    assert client_for(make_root()).get(url(document.pk)).status_code == 200


def test_pending_user_gets_403(classroom, document):
    pending = make_user("대기", classroom, status=User.Status.PENDING)
    response = client_for(pending).get(url(document.pk))
    assert response.status_code == 403
    assert response.json()["code"] == "ACCOUNT_NOT_APPROVED"


def test_anonymous_gets_401(document):
    assert APIClient().get(url(document.pk)).status_code == 401


def test_company_wiki_is_visible_to_any_class(other_classroom):
    company = Company.objects.create(name="테스트기업")
    document = WikiDocument.objects.create(
        doc_type=WikiDocument.DocType.COMPANY, title="테스트기업", company=company
    )

    response = client_for(make_user("남", other_classroom)).get(url(document.pk))

    data = response.json()["data"]
    assert (data["owner"], data["company"], data["last_edit"], data["sections"]) == (
        None,
        {"id": company.pk, "name": "테스트기업"},
        None,
        [],
    )


# 조회 수


def test_view_count_goes_up_on_every_view(owner, document):
    client = client_for(owner)
    assert client.get(url(document.pk)).json()["data"]["view_count"] == 1
    assert client.get(url(document.pk)).json()["data"]["view_count"] == 2
    document.refresh_from_db()
    assert document.view_count == 2


def test_view_count_stays_when_opened_for_edit(owner, document):
    """섹션 편집 화면이 문서를 불러올 때는 조회 수를 세지 않는다."""
    client = client_for(owner)
    data = client.get(url(document.pk), {"purpose": "edit"}).json()["data"]
    assert data["view_count"] == 0
    document.refresh_from_db()
    assert document.view_count == 0


def test_view_count_does_not_go_up_on_404(other_classroom, document):
    client_for(make_user("남", other_classroom)).get(url(document.pk))
    document.refresh_from_db()
    assert document.view_count == 0


def test_personal_wiki_subsection_flags(classroom, owner, document):
    classmate = make_user("친구", classroom)

    owner_data = client_for(owner).get(url(document.pk)).json()["data"]
    classmate_data = client_for(classmate).get(url(document.pk)).json()["data"]

    # 주인만, 취준 현황 아래에만 하위 섹션을 추가한다
    assert {s["template_key"]: s["can_add_child"] for s in owner_data["sections"]} == {
        "profile": False,
        "job_status": True,
        "quotes": False,
        "tmi": False,
    }
    assert owner_data["can_manage_sections"] is True
    assert not any(s["can_add_child"] for s in classmate_data["sections"])
    assert classmate_data["can_manage_sections"] is False
