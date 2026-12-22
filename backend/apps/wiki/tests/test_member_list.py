"""위키 구성원 목록 API."""

import pytest
from django.utils import timezone
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import AccessToken

from apps.accounts.models import Classroom, User
from apps.profiles.models import JobRole, UserDesiredRole
from apps.wiki.models import WikiDocument
from apps.wiki.services import create_personal_wiki, update_section

pytestmark = pytest.mark.django_db

URL = "/api/v1/wiki-documents/"


@pytest.fixture
def classroom():
    classroom, _ = Classroom.objects.get_or_create(
        cohort=16, region="대전", class_number=5, defaults={"name": "16기 대전 5반"}
    )
    return classroom


@pytest.fixture
def other_classroom():
    return Classroom.objects.create(cohort=16, region="서울", class_number=1, name="16기 서울 1반")


def make_member(name, classroom, email=None, **kwargs):
    """승인된 사용자와 개인 위키. 이름이 같은 사용자를 만들 때는 email을 따로 준다."""
    kwargs.setdefault("terms_agreed_at", timezone.now())
    kwargs.setdefault("status", User.Status.APPROVED)
    user = User.objects.create_user(
        email or f"{name}@example.com",
        "wekey-test-1234",
        name=name,
        classroom=classroom,
        **kwargs,
    )
    create_personal_wiki(user)
    return user


def make_root():
    return User.objects.create_superuser("root@example.com", "wekey-test-1234", name="루트")


def client_for(user):
    client = APIClient()
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {AccessToken.for_user(user)}")
    return client


def names(response):
    assert response.status_code == 200, response.json()
    return [row["owner"]["name"] for row in response.json()["data"]["results"]]


def edit_tmi(editor, owner, body):
    """owner의 위키 TMI 섹션을 editor가 고친다 (문서 수정 시각이 바뀐다)."""
    document = owner.wiki_documents.get()
    section = document.sections.get(template_key="tmi")
    update_section(
        editor,
        document,
        section.pk,
        {"heading": section.heading, "body": body, "version": section.version},
    )


def test_lists_my_class_by_name(classroom, other_classroom):
    me = make_member("나", classroom)
    friend = make_member("친구", classroom)
    make_member("가나", classroom)
    make_member("남", other_classroom)
    # 내 위키가 맨 앞, 나머지는 이름순이고 편집해도 순서는 그대로다
    edit_tmi(me, friend, "친구 위키를 고쳤어요")

    assert names(client_for(me).get(URL)) == ["나", "가나", "친구"]
    assert names(client_for(friend).get(URL)) == ["친구", "가나", "나"]


def test_same_name_keeps_created_order(classroom):
    me = make_member("나", classroom)
    first = make_member("김민수", classroom, email="first@example.com")
    second = make_member("김민수", classroom, email="second@example.com")
    edit_tmi(me, first, "먼저 만든 사람 위키를 나중에 고침")

    ids = [row["owner"]["id"] for row in client_for(me).get(URL).json()["data"]["results"]]

    assert ids == [me.pk, first.pk, second.pk]


def test_card_fields(classroom):
    me = make_member("나", classroom, headline="백엔드 지망")
    friend = make_member("친구", classroom)
    role = JobRole.objects.create(slug="backend-test", name="백엔드")
    UserDesiredRole.objects.create(user=friend, job_role=role, priority=1)
    edit_tmi(me, friend, "고침")

    rows = client_for(me).get(URL).json()["data"]["results"]
    row = next(item for item in rows if item["owner"]["id"] == friend.pk)
    document = friend.wiki_documents.get()

    assert row["id"] == document.pk
    assert row["class"] == {"id": classroom.pk, "name": "16기 대전 5반"}
    assert row["owner"]["name"] == "친구"
    assert row["owner"]["desired_roles"] == [{"slug": "backend-test", "name": "백엔드"}]
    assert (row["edit_count"], row["view_count"], row["is_hidden"]) == (1, 0, False)
    assert row["last_edit"]["editor"] == {"id": me.pk, "name": "나"}
    assert row["last_edit"]["edited_at"] is not None


def test_hidden_document_is_shown_only_to_owner_and_root(classroom):
    me = make_member("나", classroom)
    friend = make_member("친구", classroom)
    WikiDocument.objects.filter(owner=friend).update(is_hidden=True)

    assert names(client_for(me).get(URL)) == ["나"]
    assert "친구" in names(client_for(friend).get(URL))
    assert "친구" in names(client_for(make_root()).get(URL))


def test_inactive_pending_and_deleted_are_left_out(classroom):
    me = make_member("나", classroom)
    make_member("정지", classroom, is_active=False)
    gone = make_member("삭제", classroom)
    WikiDocument.objects.filter(owner=gone).update(deleted_at=timezone.now())
    waiting = make_member("대기", classroom)
    User.objects.filter(pk=waiting.pk).update(status=User.Status.PENDING)

    assert names(client_for(me).get(URL)) == ["나"]


def test_root_sees_all_or_chosen_class(classroom, other_classroom):
    make_member("나", classroom)
    make_member("남", other_classroom)
    root = make_root()

    assert sorted(names(client_for(root).get(URL))) == ["나", "남"]
    assert names(client_for(root).get(URL, {"class_id": other_classroom.pk})) == ["남"]


def test_class_id_is_ignored_for_members(classroom, other_classroom):
    me = make_member("나", classroom)
    make_member("남", other_classroom)

    assert names(client_for(me).get(URL, {"class_id": other_classroom.pk})) == ["나"]


def test_search_by_name(classroom):
    me = make_member("김나연", classroom)
    make_member("박친구", classroom)

    assert names(client_for(me).get(URL, {"q": " 나연 "})) == ["김나연"]


def test_pagination(classroom):
    me = make_member("나", classroom)
    for index in range(3):
        make_member(f"친구{index}", classroom)

    data = client_for(me).get(URL, {"page_size": 2, "page": 2}).json()["data"]

    assert data["count"] == 4
    assert len(data["results"]) == 2


@pytest.mark.parametrize("params", [{"page_size": 0}, {"class_id": "abc"}, {"q": "가" * 51}])
def test_invalid_params(classroom, params):
    me = make_member("나", classroom)

    response = client_for(me).get(URL, params)

    assert response.status_code == 400
    assert response.json()["code"] == "VALIDATION_ERROR"


def test_needs_approval(classroom):
    pending = User.objects.create_user(
        "wait@example.com",
        "wekey-test-1234",
        name="대기",
        classroom=classroom,
        terms_agreed_at=timezone.now(),
    )

    assert client_for(pending).get(URL).status_code == 403


def test_my_wiki_first_on_first_page_even_late_in_name_order(classroom):
    # 이름이 가장 늦어도 내 위키는 첫 페이지 맨 앞에 있고, 다음 페이지에 다시 나오지 않는다
    for index in range(25):
        make_member(f"가{index:02d}", classroom)
    me = make_member("힣", classroom)
    client = client_for(me)

    first = names(client.get(URL))
    second = names(client.get(URL, {"page": 2}))

    assert first[:2] == ["힣", "가00"]
    assert "힣" not in second and len(first) + len(second) == 26


def test_root_without_wiki_sees_name_order(classroom):
    make_member("나", classroom)
    make_member("가나", classroom)

    assert names(client_for(make_root()).get(URL)) == ["가나", "나"]
