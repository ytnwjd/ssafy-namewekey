"""메인 커뮤니티 위젯 API 테스트."""

from datetime import timedelta

import pytest
from django.utils import timezone
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import AccessToken

from apps.accounts.models import Classroom, User
from apps.main.tests.test_notices import make_user
from apps.posts.models import Post
from apps.wiki.models import WikiRevision, WikiSection
from apps.wiki.services import create_personal_wiki

pytestmark = pytest.mark.django_db

URL = "/api/v1/main/community/"


def get(user):
    client = APIClient()
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {AccessToken.for_user(user)}")
    response = client.get(URL)
    assert response.status_code == 200
    return response.json()["data"]


def classroom(number):
    return Classroom.objects.create(
        name=f"테스트 99기 서울 {number}반", cohort=99, region="서울", class_number=number
    )


def member(name, room):
    user = make_user(name, room)
    create_personal_wiki(user)
    return user


def post(author, title, days_ago=0, **kwargs):
    kwargs.setdefault("status", Post.Status.PUBLISHED)
    return Post.objects.create(
        classroom=author.classroom,
        author=author,
        category=Post.Category.TECH,
        title=title,
        published_at=timezone.now() - timedelta(days=days_ago),
        **kwargs,
    )


def edit(user, owner, body, summary="고침", heading_key="tmi"):
    """owner 위키 섹션을 user가 고친 것처럼 이력을 남긴다."""
    section = WikiSection.objects.get(document__owner=owner, template_key=heading_key)
    section.version += 1
    section.save(update_fields=["version"])
    return WikiRevision.objects.create(
        section=section,
        document=section.document,
        version=section.version,
        heading=section.heading,
        body=body,
        editor=user,
        summary=summary,
    )


@pytest.fixture
def rooms():
    return classroom(1), classroom(2)


def test_recent_posts_only_my_class_and_published(rooms):
    mine, other = rooms
    me = member("나", mine)
    stranger = member("남", other)
    post(me, "옛 글", days_ago=10)
    post(me, "새 글")
    post(me, "임시", status=Post.Status.DRAFT)
    post(me, "숨김", is_hidden=True)
    post(me, "삭제", deleted_at=timezone.now())
    post(stranger, "다른 반")

    data = get(me)

    assert [item["title"] for item in data["recent_posts"]] == ["새 글", "옛 글"]
    # 최근 7일 새 자료는 "새 글" 하나
    assert data["briefing"]["new_post_count"] == 1


def test_recent_wiki_edits(rooms):
    mine, other = rooms
    me = member("나", mine)
    friend = member("친구", mine)
    stranger = member("남", other)
    edit(friend, me, "내 TMI", summary="TMI 추가")
    hidden = edit(friend, friend, "숨길 내용")
    hidden.is_hidden = True
    hidden.save(update_fields=["is_hidden"])
    edit(stranger, stranger, "다른 반 편집")

    data = get(me)

    # 위키 생성 기본 섹션 · 숨긴 버전 · 다른 반은 빠진다
    edits = data["recent_wiki_edits"]
    assert len(edits) == 1
    assert edits[0]["document"]["title"] == "나"
    assert edits[0]["heading"] == "TMI"
    assert edits[0]["summary"] == "TMI 추가"
    assert edits[0]["editor"]["name"] == "친구"
    # 기본 섹션을 친구가 고친 것: 추가가 아니라 수정, 주인이 아님
    assert (edits[0]["is_new"], edits[0]["by_owner"]) == (False, False)
    assert data["briefing"]["wiki_edit_count"] == 1


def test_hidden_wiki_is_seen_only_by_owner(rooms):
    mine, _ = rooms
    me = member("나", mine)
    friend = member("친구", mine)
    friend.wiki_documents.update(is_hidden=True)
    edit(friend, friend, "숨긴 위키 편집")

    mine_view = get(me)
    friend_view = get(friend)

    assert [card["owner"]["name"] for card in mine_view["classmates"]] == ["나"]
    assert mine_view["recent_wiki_edits"] == []
    assert mine_view["briefing"]["classmate_count"] == 1
    assert {card["owner"]["name"] for card in friend_view["classmates"]} == {"나", "친구"}
    assert len(friend_view["recent_wiki_edits"]) == 1


def test_classmates_mine_first_then_name_order(rooms):
    mine, _ = rooms
    me = member("하늘", mine)
    friend = member("나리", mine)
    member("가람", mine)
    # 편집해도 순서는 그대로, 나는 이름이 늦어도 맨 앞이다
    edit(friend, friend, "방금 고침")

    assert [card["owner"]["name"] for card in get(me)["classmates"]] == ["하늘", "가람", "나리"]
    assert [card["owner"]["name"] for card in get(friend)["classmates"]] == ["나리", "가람", "하늘"]


def test_classmates_skip_inactive_and_other_class(rooms):
    mine, other = rooms
    me = member("나", mine)
    member("다른 반", other)
    gone = member("탈퇴", mine)
    gone.is_active = False
    gone.save(update_fields=["is_active"])
    pending = make_user("대기", mine, status=User.Status.PENDING)
    create_personal_wiki(pending)

    data = get(me)

    assert [card["owner"]["name"] for card in data["classmates"]] == ["나"]


def test_editor_who_left_is_null(rooms):
    mine, _ = rooms
    me = member("나", mine)
    revision = edit(me, me, "내용")
    WikiRevision.objects.filter(pk=revision.pk).update(editor=None)

    assert get(me)["recent_wiki_edits"][0]["editor"] is None


def test_root_without_class_gets_empty(rooms):
    root = make_user("루트", None, role=User.Role.ROOT)

    data = get(root)

    assert data["recent_posts"] == []
    assert data["classmates"] == []
    assert data["briefing"]["classmate_count"] == 0


def test_query_count_does_not_grow_with_members(rooms, django_assert_max_num_queries):
    mine, _ = rooms
    me = member("나", mine)
    for number in range(8):
        friend = member(f"친구{number}", mine)
        post(friend, f"글{number}")
        edit(friend, friend, "내용")

    with django_assert_max_num_queries(15):
        get(me)


def test_login_required(client):
    assert client.get(URL).status_code == 401


def add_child(owner, heading):
    """owner 위키 취준 현황 아래 하위 섹션을 만든다."""
    parent = WikiSection.objects.get(document__owner=owner, template_key="job_status")
    return WikiSection.objects.create(
        document=parent.document, parent=parent, heading=heading, sort_order=0, edit_scope="owner"
    )


def edit_section(user, section, body):
    section.version += 1
    section.save(update_fields=["version"])
    return WikiRevision.objects.create(
        section=section,
        document=section.document,
        version=section.version,
        heading=section.heading,
        body=body,
        editor=user,
        summary="고침",
    )


def test_hidden_section_edits_are_not_shown_or_counted(rooms):
    """숨긴 섹션 · 숨긴 상위 섹션의 하위 섹션 편집은 문서처럼 메인에서도 안 보인다."""
    mine, _ = rooms
    me = member("나", mine)
    friend = member("친구", mine)
    shown = edit(friend, friend, "보이는 편집", heading_key="tmi")
    hidden_section = WikiSection.objects.get(document__owner=friend, template_key="quotes")
    edit_section(friend, hidden_section, "숨긴 섹션 편집")
    hidden_section.is_hidden = True
    hidden_section.save(update_fields=["is_hidden"])
    child = add_child(friend, "Java")
    edit_section(friend, child, "숨긴 상위 아래 편집")
    WikiSection.objects.filter(pk=child.parent_id).update(is_hidden=True)

    data = get(me)

    assert [item["id"] for item in data["recent_wiki_edits"]] == [shown.pk]
    assert data["briefing"]["wiki_edit_count"] == 1


def test_visible_child_section_edit_is_shown(rooms):
    mine, _ = rooms
    me = member("나", mine)
    child_edit = edit_section(me, add_child(me, "Java"), "자바 공부")

    data = get(me)

    assert [item["id"] for item in data["recent_wiki_edits"]] == [child_edit.pk]
    assert data["briefing"]["wiki_edit_count"] == 1
    # 주인이 자기 하위 섹션을 고친 것 (2번째 버전): 수정, 주인
    assert data["recent_wiki_edits"][0]["is_new"] is False
    assert data["recent_wiki_edits"][0]["by_owner"] is True


def test_first_version_of_section_is_new(rooms):
    mine, _ = rooms
    me = member("나", mine)
    friend = member("친구", mine)
    section = add_child(me, "Java")
    WikiRevision.objects.create(
        section=section,
        document=section.document,
        version=1,
        heading=section.heading,
        body="",
        editor=friend,
        summary="하위 섹션 추가",
    )

    item = get(me)["recent_wiki_edits"][0]

    assert (item["heading"], item["is_new"], item["by_owner"]) == ("Java", True, False)


def test_classmates_are_not_cut_before_role_filter(rooms):
    """화면이 직군으로 거르므로 반 친구를 자르지 않고 모두 준다."""
    mine, _ = rooms
    me = member("나", mine)
    for n in range(55):
        member(f"친구{n}", mine)

    data = get(me)

    assert len(data["classmates"]) == 56
    assert data["briefing"]["classmate_count"] == 56
