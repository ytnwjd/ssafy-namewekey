"""시연 · 발표 마스킹 (settings.DEMO_MASKING) 테스트."""

import pytest
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import AccessToken

from apps.accounts.masking import display_name, mask_name
from apps.accounts.models import User
from apps.chat.services import ensure_default_room, join_default_rooms, send_message
from apps.main.tests.test_community import classroom, edit, member, post
from apps.wiki.models import WikiDocument

pytestmark = pytest.mark.django_db


def client_for(user):
    client = APIClient()
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {AccessToken.for_user(user)}")
    return client


def get_data(user, url, **params):
    response = client_for(user).get(url, params)
    assert response.status_code == 200
    return response.json()["data"]


@pytest.fixture
def masking(settings):
    settings.DEMO_MASKING = True


@pytest.fixture
def people():
    """같은 반: 시연 동의한 나, 동의하지 않은 친구 (사진 · GitHub 주소 있음)."""
    room = classroom(1)
    me = member("나동의", room)
    User.objects.filter(pk=me.pk).update(is_demo_consented=True)
    me.refresh_from_db()
    friend = member("유수정", room)
    User.objects.filter(pk=friend.pk).update(
        profile_image="profiles/" + "a" * 32 + ".webp", github_url="https://github.com/friend"
    )
    friend.refresh_from_db()
    return me, friend


@pytest.mark.parametrize(
    ("name", "expected"),
    [("유수정", "유**"), ("김수", "김*"), ("한", "한*"), (" 남궁민수 ", "남***"), ("", "")],
)
def test_mask_name(name, expected):
    assert mask_name(name) == expected


def test_display_name_needs_masking_and_no_consent(settings):
    assert display_name("유수정", False) == "유수정"
    settings.DEMO_MASKING = True
    assert display_name("유수정", False) == "유**"
    assert display_name("유수정", True) == "유수정"
    assert display_name(None, None) is None


def test_off_by_default_shows_real_names(people):
    me, friend = people
    edit(friend, friend, "TMI")

    data = get_data(me, "/api/v1/main/community/")

    assert data["recent_wiki_edits"][0]["document"]["title"] == "유수정"
    assert data["recent_wiki_edits"][0]["editor"]["name"] == "유수정"


def test_chat_sender_and_last_message_are_masked(people, masking):
    me, friend = people
    join_default_rooms(me)
    join_default_rooms(friend)
    room = ensure_default_room(me.classroom)
    send_message(me, room, "안녕")
    send_message(friend, room, "반가워")

    messages = get_data(me, f"/api/v1/chat-rooms/{room.pk}/messages/")["results"]
    rooms = get_data(me, "/api/v1/chat-rooms/")

    senders = {m["content"]: m["sender"] for m in messages}
    assert senders["반가워"]["name"] == "유**"
    assert senders["반가워"]["profile_image"] == ""
    # 동의한 사람은 그대로
    assert senders["안녕"]["name"] == "나동의"
    assert rooms[0]["last_message"]["sender_name"] == "유**"


def test_post_author_is_masked(people, masking):
    me, friend = people
    post(me, "내 글")
    theirs = post(friend, "친구 글")

    rows = {row["title"]: row["author"] for row in get_data(me, "/api/v1/posts/")["results"]}
    detail = get_data(me, f"/api/v1/posts/{theirs.pk}/")

    assert rows["친구 글"] == {"id": friend.pk, "name": "유**", "profile_image": ""}
    assert rows["내 글"]["name"] == "나동의"
    assert detail["author"]["name"] == "유**"


def test_wiki_member_card_hides_owner_title_and_editor(people, masking):
    me, friend = people
    edit(friend, me, "내 위키를 친구가 고침")

    cards = {row["owner"]["id"]: row for row in get_data(me, "/api/v1/wiki-documents/")["results"]}

    theirs = cards[friend.pk]
    assert theirs["title"] == "유**"
    assert theirs["owner"]["name"] == "유**"
    assert theirs["owner"]["profile_image"] == ""
    assert theirs["owner"]["github_url"] == ""
    mine = cards[me.pk]
    assert mine["title"] == "나동의"
    assert mine["last_edit"]["editor"]["name"] == "유**"


def test_wiki_member_search_skips_masked_people(people, masking):
    me, friend = people

    found = get_data(me, "/api/v1/wiki-documents/", q="유수정")["results"]
    mine = get_data(me, "/api/v1/wiki-documents/", q="나동")["results"]

    assert found == []
    assert [row["owner"]["id"] for row in mine] == [me.pk]


def test_wiki_document_detail_hides_owner_and_editor(people, masking):
    me, friend = people
    edit(friend, friend, "TMI")
    document = WikiDocument.objects.get(owner=friend)

    data = get_data(me, f"/api/v1/wiki-documents/{document.pk}/")

    assert data["title"] == "유**"
    assert data["owner"]["name"] == "유**"
    assert data["owner"]["profile_image"] == ""
    assert data["last_edit"]["editor"]["name"] == "유**"


def test_wiki_revisions_hide_editor(people, masking):
    me, friend = people
    edit(friend, friend, "TMI")
    document = WikiDocument.objects.get(owner=friend)

    data = get_data(me, f"/api/v1/wiki-documents/{document.pk}/revisions/")

    assert {row["editor"]["name"] for row in data["results"]} == {"유**"}


def test_main_community_hides_title_and_editor(people, masking):
    me, friend = people
    edit(friend, friend, "TMI")

    data = get_data(me, "/api/v1/main/community/")

    recent = data["recent_wiki_edits"][0]
    assert recent["document"]["title"] == "유**"
    assert recent["editor"]["name"] == "유**"
    classmates = {row["owner"]["id"]: row for row in data["classmates"]}
    assert classmates[friend.pk]["title"] == "유**"


def test_my_own_info_is_not_masked(people, masking):
    _, friend = people

    me_data = get_data(friend, "/api/v1/users/me/")
    profile = get_data(friend, "/api/v1/users/me/profile/")

    assert me_data["name"] == "유수정"
    assert profile["name"] == "유수정"
    assert profile["github_url"] == "https://github.com/friend"
