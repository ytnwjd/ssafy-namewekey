"""위키 섹션 편집 API."""

from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import pytest
from django.db import connection
from django.utils import timezone
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import AccessToken

from apps.accounts.models import Classroom, User
from apps.common.exceptions import BusinessError
from apps.common.models import BannedWord
from apps.companies.models import Company
from apps.wiki.models import WikiDocument, WikiRevision, WikiSection
from apps.wiki.services import create_personal_wiki, update_section

pytestmark = pytest.mark.django_db


def url(document_id, section_id):
    return f"/api/v1/wiki-documents/{document_id}/sections/{section_id}/"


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


def edit(user, target, **changes):
    payload = {"heading": target.heading, "body": target.body, "version": target.version}
    payload.update(changes)
    return client_for(user).patch(url(target.document_id, target.pk), payload, format="json")


def error_code(response):
    return response.json()["code"]


# 저장


def test_owner_edits_section(owner, document):
    profile = section(document, "profile")

    response = edit(owner, profile, heading=" 자기소개 ", body="## 안녕", summary=" 소개 추가 ")

    assert response.status_code == 200
    data = response.json()["data"]
    assert (data["id"], data["heading"], data["body"], data["version"]) == (
        profile.pk,
        "자기소개",
        "## 안녕",
        2,
    )
    assert data["can_edit"] is True
    assert "children" not in data

    profile.refresh_from_db()
    assert (profile.heading, profile.version, profile.last_edited_by) == ("자기소개", 2, owner)

    revision = WikiRevision.objects.get(section=profile, version=2)
    assert (revision.heading, revision.body, revision.editor, revision.summary) == (
        "자기소개",
        "## 안녕",
        owner,
        "소개 추가",
    )
    document.refresh_from_db()
    assert document.edit_count == 1


def test_classmate_edits_class_section(classmate, document):
    quotes = section(document, "quotes")

    response = edit(classmate, quotes, body="오늘도 화이팅")

    assert response.status_code == 200
    assert WikiRevision.objects.get(section=quotes, version=2).editor == classmate


def test_summary_is_optional(owner, document):
    profile = section(document, "profile")
    payload = {"heading": "프로필", "body": "내용", "version": 1}

    response = client_for(owner).patch(url(document.pk, profile.pk), payload, format="json")

    assert response.status_code == 200
    assert WikiRevision.objects.get(section=profile, version=2).summary == ""


def test_nothing_changed_is_not_saved(owner, document):
    profile = section(document, "profile")

    response = edit(owner, profile)

    assert response.status_code == 200
    assert response.json()["data"]["version"] == 1
    assert WikiRevision.objects.filter(section=profile).count() == 1
    document.refresh_from_db()
    assert document.edit_count == 0


# 권한


def test_classmate_cannot_edit_owner_section(classmate, document):
    job_status = section(document, "job_status")

    response = edit(classmate, job_status, body="몰래 고침")

    assert response.status_code == 403
    assert error_code(response) == "WIKI_SECTION_FORBIDDEN"
    job_status.refresh_from_db()
    assert job_status.body == ""


def test_root_cannot_edit_class_section(document):
    root = User.objects.create_superuser("root@example.com", "wekey-test-1234", name="루트")

    response = edit(root, section(document, "profile"), body="루트")

    assert response.status_code == 403


def test_other_class_gets_404(other_classroom, document):
    response = edit(make_user("남", other_classroom), section(document, "profile"), body="남")

    assert response.status_code == 404


def test_hidden_section_cannot_be_edited(owner, document):
    tmi = section(document, "tmi")
    tmi.is_hidden = True
    tmi.save()

    response = edit(owner, tmi, body="다시 씀")

    assert response.status_code == 403
    assert error_code(response) == "WIKI_SECTION_FORBIDDEN"


def test_child_of_hidden_parent_cannot_be_edited(owner, document):
    job_status = section(document, "job_status")
    child = WikiSection.objects.create(
        document=document, parent=job_status, heading="하위", edit_scope="owner"
    )
    job_status.is_hidden = True
    job_status.save()

    response = edit(owner, child, body="숨긴 상위 아래")

    assert response.status_code == 403
    assert error_code(response) == "WIKI_SECTION_FORBIDDEN"
    child.refresh_from_db()
    assert child.body == ""


def test_section_of_other_document_gets_404(classroom, owner, document):
    other_document = create_personal_wiki(make_user("다른", classroom))
    other_section = section(other_document, "quotes")
    payload = {"heading": "어록", "body": "섞임", "version": 1}

    response = client_for(owner).patch(url(document.pk, other_section.pk), payload, format="json")

    assert response.status_code == 404


@pytest.mark.parametrize("pk", [2**63, 999999])
def test_missing_section_gets_404(owner, document, pk):
    payload = {"heading": "x", "body": "", "version": 1}
    assert client_for(owner).patch(url(document.pk, pk), payload, format="json").status_code == 404


def test_pending_user_gets_403(classroom, document):
    pending = make_user("대기", classroom, status=User.Status.PENDING)

    response = edit(pending, section(document, "profile"), body="대기")

    assert error_code(response) == "ACCOUNT_NOT_APPROVED"


# 편집 권한 바꾸기


def test_owner_changes_edit_scope_with_new_version_but_no_revision(owner, document):
    quotes = section(document, "quotes")

    response = edit(owner, quotes, edit_scope="owner")

    assert response.status_code == 200
    data = response.json()["data"]
    assert (data["edit_scope"], data["version"]) == ("owner", 2)
    assert WikiRevision.objects.filter(section=quotes).count() == 1
    document.refresh_from_db()
    assert document.edit_count == 0


def test_stale_tab_cannot_revert_edit_scope(owner, document):
    quotes = section(document, "quotes")
    assert edit(owner, quotes, edit_scope="owner").status_code == 200

    # 다른 탭은 아직 version 1 · class를 들고 있다
    response = edit(owner, quotes, body="다른 탭에서 쓴 글", edit_scope="class")

    assert response.status_code == 409
    assert response.json()["details"]["section"]["edit_scope"] == "owner"
    quotes.refresh_from_db()
    assert (quotes.edit_scope, quotes.body) == ("owner", "")


def test_revision_version_follows_section_version_after_scope_change(owner, document):
    quotes = section(document, "quotes")
    assert edit(owner, quotes, edit_scope="owner").status_code == 200
    quotes.refresh_from_db()

    assert edit(owner, quotes, body="새 어록").json()["data"]["version"] == 3
    versions = WikiRevision.objects.filter(section=quotes).values_list("version", flat=True)
    assert sorted(versions) == [1, 3]


def test_classmate_cannot_change_edit_scope(classmate, document):
    quotes = section(document, "quotes")

    response = edit(classmate, quotes, body="바꿈", edit_scope="owner")

    assert response.status_code == 403
    quotes.refresh_from_db()
    assert (quotes.edit_scope, quotes.body) == ("class", "")


def test_classmate_may_send_current_edit_scope(classmate, document):
    response = edit(classmate, section(document, "quotes"), body="그대로", edit_scope="class")

    assert response.status_code == 200


def test_all_scope_is_not_allowed_for_personal_wiki(owner, document):
    response = edit(owner, section(document, "quotes"), edit_scope="all")

    assert response.status_code == 400
    assert "edit_scope" in response.json()["details"]


def test_company_wiki_is_editable_by_any_class_but_scope_is_fixed(other_classroom):
    company = Company.objects.create(name="테스트기업")
    document = WikiDocument.objects.create(
        doc_type=WikiDocument.DocType.COMPANY, title="테스트기업", company=company
    )
    overview = WikiSection.objects.create(
        document=document, heading="기업 개요", edit_scope=WikiSection.EditScope.ALL
    )
    stranger = make_user("남", other_classroom)

    assert edit(stranger, overview, body="개요").status_code == 200
    overview.refresh_from_db()
    assert edit(stranger, overview, edit_scope="class").status_code == 403


# 금칙어


@pytest.mark.parametrize("field", ["heading", "body", "summary"])
def test_banned_word_blocks_save(owner, document, field):
    BannedWord.objects.create(word="바보")
    tmi = section(document, "tmi")

    # 요약만 바뀌면 저장하지 않으므로 본문도 같이 고친다
    response = edit(owner, tmi, **{"body": "새 본문", field: "나는 바 보"})

    assert response.status_code == 400
    assert error_code(response) == "BANNED_WORD_INCLUDED"
    assert response.json()["details"] == {"word": "바보"}
    tmi.refresh_from_db()
    assert (tmi.version, tmi.revisions.count()) == (1, 1)


def test_class_banned_word_applies_only_to_that_class(owner, document, other_classroom):
    BannedWord.objects.create(word="다른반말", classroom=other_classroom)
    BannedWord.objects.create(word="우리반말", classroom=owner.classroom)
    tmi = section(document, "tmi")

    assert edit(owner, tmi, body="다른반말").status_code == 200
    tmi.refresh_from_db()
    assert error_code(edit(owner, tmi, body="우리반말")) == "BANNED_WORD_INCLUDED"


def test_inactive_banned_word_is_ignored(owner, document):
    BannedWord.objects.create(word="바보", is_active=False)

    assert edit(owner, section(document, "tmi"), body="바보").status_code == 200


def test_company_wiki_checks_only_all_class_words(classroom):
    company = Company.objects.create(name="테스트기업")
    document = WikiDocument.objects.create(
        doc_type=WikiDocument.DocType.COMPANY, title="테스트기업", company=company
    )
    overview = WikiSection.objects.create(
        document=document, heading="기업 개요", edit_scope=WikiSection.EditScope.ALL
    )
    BannedWord.objects.create(word="반단어", classroom=classroom)
    BannedWord.objects.create(word="전체단어")
    editor = make_user("편집", classroom)

    assert edit(editor, overview, body="반단어").status_code == 200
    overview.refresh_from_db()
    assert error_code(edit(editor, overview, body="전체단어")) == "BANNED_WORD_INCLUDED"


def test_scope_only_change_skips_banned_word_check(owner, document):
    tmi = section(document, "tmi")
    WikiSection.objects.filter(pk=tmi.pk).update(body="바보")
    tmi.refresh_from_db()
    BannedWord.objects.create(word="바보")

    assert edit(owner, tmi, edit_scope="owner").status_code == 200


# 동시 편집


def test_stale_version_gets_409_with_latest_section(owner, classmate, document):
    quotes = section(document, "quotes")
    assert edit(classmate, quotes, body="친구가 먼저").status_code == 200

    # quotes는 아직 version 1을 들고 있다
    response = edit(owner, quotes, body="내가 나중")

    assert response.status_code == 409
    body = response.json()
    assert body["code"] == "WIKI_EDIT_CONFLICT"
    latest = body["details"]["section"]
    assert (latest["id"], latest["version"], latest["body"]) == (quotes.pk, 2, "친구가 먼저")
    # 충돌 안내에 누가 먼저 저장했는지 보여 준다
    assert latest["last_edited_by"]["name"] == "친구"
    quotes.refresh_from_db()
    assert quotes.body == "친구가 먼저"


@pytest.mark.django_db(transaction=True, serialized_rollback=True)
def test_simultaneous_saves_with_same_version_succeed_once(classroom):
    owner = make_user("주인", classroom)
    classmate = make_user("친구", classroom)
    document = create_personal_wiki(owner)
    quotes = section(document, "quotes")
    barrier = Barrier(2)

    def save(user):
        """같은 version 1로 저장한다. 성공하면 True."""
        try:
            barrier.wait(timeout=5)
            data = {"heading": "어록", "body": f"{user.name}의 글", "version": 1}
            update_section(user, document, quotes.pk, data)
        except BusinessError as error:
            assert error.code == "WIKI_EDIT_CONFLICT"
            return False
        finally:
            connection.close()
        return True

    with ThreadPoolExecutor(2) as pool:
        assert sorted(pool.map(save, [owner, classmate])) == [False, True]

    quotes.refresh_from_db()
    assert quotes.version == 2
    assert WikiRevision.objects.filter(section=quotes).count() == 2


# 입력 검사


@pytest.mark.parametrize(
    ("changes", "field"),
    [
        ({"heading": "   "}, "heading"),
        ({"heading": "가" * 101}, "heading"),
        ({"body": "가" * 20001}, "body"),
        ({"version": 0}, "version"),
        ({"summary": "가" * 201}, "summary"),
    ],
)
def test_invalid_input_gets_400(owner, document, changes, field):
    response = edit(owner, section(document, "profile"), **changes)

    assert response.status_code == 400
    assert field in response.json()["details"]


def test_body_keeps_leading_spaces(owner, document):
    profile = section(document, "profile")

    edit(owner, profile, body="    들여 쓴 코드")

    profile.refresh_from_db()
    assert profile.body == "    들여 쓴 코드"
