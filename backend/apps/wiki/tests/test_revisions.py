"""위키 편집 이력 목록 · 버전 비교 API."""

import pytest
from django.utils import timezone
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import AccessToken

from apps.accounts.models import Classroom, User
from apps.wiki.models import WikiRevision, WikiSection
from apps.wiki.services import create_personal_wiki, update_section

pytestmark = pytest.mark.django_db


def revisions_url(document_id, **params):
    query = "&".join(f"{key}={value}" for key, value in params.items())
    return f"/api/v1/wiki-documents/{document_id}/revisions/" + (f"?{query}" if query else "")


def compare_url(document_id, from_id, to_id):
    return f"/api/v1/wiki-documents/{document_id}/revisions/compare/?from={from_id}&to={to_id}"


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


def section(document, template_key):
    return document.sections.get(template_key=template_key)


def edit(user, document, target, body, summary="", **extra):
    """서비스로 섹션을 고친다 (API 검사는 test_section_edit에서 한다)."""
    target.refresh_from_db()
    data = {"heading": target.heading, "body": body, "version": target.version, "summary": summary}
    data.update(extra)
    return update_section(user, document, target.pk, data)


def results(response):
    return response.json()["data"]["results"]


def latest(target):
    return target.revisions.order_by("-version").first()


# 편집 이력 목록


def test_list_shows_newest_first_with_previous_version(document, owner, classmate):
    tmi = section(document, "tmi")
    edit(classmate, document, tmi, "고양이를 키워요", summary="TMI 추가")

    rows = results(client_for(owner).get(revisions_url(document.pk)))

    first = tmi.revisions.get(version=1)
    second = tmi.revisions.get(version=2)
    assert rows[0] == {
        "id": second.pk,
        "section_id": tmi.pk,
        "section_heading": "TMI",
        "version": 2,
        "heading": "TMI",
        "summary": "TMI 추가",
        "editor": {"id": classmate.pk, "name": "친구"},
        "is_hidden": False,
        "can_hide": False,
        "previous_id": first.pk,
        "created_at": rows[0]["created_at"],
    }
    # 문서를 만들 때 섹션마다 version 1이 생긴다
    assert len(rows) == document.sections.count() + 1
    assert all(row["previous_id"] is None for row in rows[1:])
    assert "body" not in rows[0]


def test_previous_skips_scope_only_versions(document, owner):
    quotes = section(document, "quotes")
    edit(owner, document, quotes, "v2")
    # 권한만 바꾸면 version은 오르지만 이력은 남지 않는다
    edit(owner, document, quotes, "v2", edit_scope=WikiSection.EditScope.OWNER)
    edit(owner, document, quotes, "v4")

    rows = results(client_for(owner).get(revisions_url(document.pk, section_id=quotes.pk)))

    assert [row["version"] for row in rows] == [4, 2, 1]
    assert rows[0]["previous_id"] == quotes.revisions.get(version=2).pk


def test_list_filters_by_section(document, owner):
    tmi = section(document, "tmi")
    edit(owner, document, tmi, "바뀜")

    rows = results(client_for(owner).get(revisions_url(document.pk, section_id=tmi.pk)))

    assert {row["section_id"] for row in rows} == {tmi.pk}
    assert len(rows) == 2


def test_list_pages_by_cursor(document, owner):
    tmi = section(document, "tmi")
    for number in range(30):
        edit(owner, document, tmi, f"본문 {number}")
    client = client_for(owner)

    first = client.get(revisions_url(document.pk)).json()["data"]
    second = client.get(first["next"]).json()["data"]

    total = WikiRevision.objects.filter(document=document).count()
    assert len(first["results"]) == 30
    assert len(first["results"]) + len(second["results"]) == total


def test_withdrawn_editor_is_null(document, owner, classroom):
    friend = make_user("탈퇴", classroom)
    edit(friend, document, section(document, "tmi"), "안녕")
    friend.delete()

    rows = results(client_for(owner).get(revisions_url(document.pk)))

    assert rows[0]["editor"] is None


def test_hidden_revision_has_no_heading_or_summary(document, owner):
    tmi = section(document, "tmi")
    edit(owner, document, tmi, "숨길 내용", summary="숨길 내용 추가")
    WikiRevision.objects.filter(pk=latest(tmi).pk).update(is_hidden=True)

    row = results(client_for(owner).get(revisions_url(document.pk, section_id=tmi.pk)))[0]

    assert (row["is_hidden"], row["heading"], row["section_heading"]) == (True, None, "TMI")
    assert row["summary"] is None


def test_summary_of_hidden_section_is_null(document, owner):
    tmi = section(document, "tmi")
    edit(owner, document, tmi, "숨길 내용", summary="숨길 내용 추가")
    WikiSection.objects.filter(pk=tmi.pk).update(is_hidden=True)

    row = results(client_for(owner).get(revisions_url(document.pk, section_id=tmi.pk)))[0]

    assert (row["is_hidden"], row["summary"]) == (False, None)


def test_children_of_hidden_section_are_left_out(document, owner):
    parent = section(document, "job_status")
    child = WikiSection.objects.create(
        document=document, parent=parent, heading="코테 준비", edit_scope="owner"
    )
    WikiRevision.objects.create(
        section=child, document=document, version=1, heading="코테 준비", body="", editor=owner
    )
    WikiSection.objects.filter(pk=parent.pk).update(is_hidden=True)

    rows = results(client_for(owner).get(revisions_url(document.pk)))

    section_ids = {row["section_id"] for row in rows}
    assert child.pk not in section_ids
    assert parent.pk in section_ids


@pytest.mark.parametrize("value", ["abc", "0", str(2**63)])
def test_invalid_section_filter_is_400(document, owner, value):
    response = client_for(owner).get(revisions_url(document.pk, section_id=value))

    assert response.status_code == 400
    assert response.json()["code"] == "VALIDATION_ERROR"


def test_other_class_cannot_see_history(document):
    other = Classroom.objects.create(cohort=16, region="서울", class_number=1, name="16기 서울 1반")
    stranger = make_user("남", other)

    assert client_for(stranger).get(revisions_url(document.pk)).status_code == 404
    assert client_for(stranger).get(revisions_url(2**63)).status_code == 404


# 버전 비교


def test_compare_returns_both_versions(document, owner, classmate):
    tmi = section(document, "tmi")
    edit(classmate, document, tmi, "첫 줄\n둘째 줄", summary="추가")
    old, new = tmi.revisions.get(version=1), tmi.revisions.get(version=2)

    data = client_for(owner).get(compare_url(document.pk, old.pk, new.pk)).json()["data"]

    assert data["section"] == {"id": tmi.pk, "heading": "TMI", "is_hidden": False}
    assert list(data) == ["section", "from", "to"]
    assert (data["from"]["version"], data["from"]["body"]) == (1, old.body)
    assert data["to"] == {
        "id": new.pk,
        "version": 2,
        "heading": "TMI",
        "body": "첫 줄\n둘째 줄",
        "summary": "추가",
        "editor": {"id": classmate.pk, "name": "친구"},
        "is_hidden": False,
        "created_at": data["to"]["created_at"],
    }


def test_compare_hides_body_of_hidden_version_and_hidden_section(document, owner):
    tmi = section(document, "tmi")
    edit(owner, document, tmi, "숨길 내용", summary="숨길 내용 추가")
    old, new = tmi.revisions.get(version=1), tmi.revisions.get(version=2)
    WikiRevision.objects.filter(pk=new.pk).update(is_hidden=True)
    client = client_for(owner)

    data = client.get(compare_url(document.pk, old.pk, new.pk)).json()["data"]
    assert (data["to"]["heading"], data["to"]["body"], data["to"]["summary"]) == (None, None, None)
    assert data["from"]["body"] == old.body

    WikiSection.objects.filter(pk=tmi.pk).update(is_hidden=True)
    data = client.get(compare_url(document.pk, old.pk, new.pk)).json()["data"]
    assert (data["from"]["body"], data["from"]["summary"]) == (None, None)
    assert data["section"]["is_hidden"] is True


def test_compare_needs_same_section(document, owner):
    tmi = latest(section(document, "tmi"))
    quotes = latest(section(document, "quotes"))

    response = client_for(owner).get(compare_url(document.pk, tmi.pk, quotes.pk))

    assert response.status_code == 400
    assert response.json()["code"] == "WIKI_COMPARE_INVALID"


def test_compare_with_revision_of_other_document_is_404(document, owner, classmate):
    other_document = create_personal_wiki(classmate)
    mine = latest(section(document, "tmi"))
    theirs = latest(section(other_document, "tmi"))

    response = client_for(owner).get(compare_url(document.pk, mine.pk, theirs.pk))

    assert response.status_code == 404


@pytest.mark.parametrize("query", ["", "?from=1", "?from=a&to=1", f"?from=1&to={2**63}"])
def test_compare_needs_two_ids(document, owner, query):
    url = f"/api/v1/wiki-documents/{document.pk}/revisions/compare/{query}"

    response = client_for(owner).get(url)

    assert response.status_code == 400
    assert response.json()["code"] == "VALIDATION_ERROR"


def test_other_class_cannot_compare(document):
    other = Classroom.objects.create(cohort=16, region="서울", class_number=1, name="16기 서울 1반")
    stranger = make_user("남", other)
    revision = latest(section(document, "tmi"))

    response = client_for(stranger).get(compare_url(document.pk, revision.pk, revision.pk))

    assert response.status_code == 404
