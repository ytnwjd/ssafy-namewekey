"""전체 채팅방 목록 · 채팅방 참여."""

import pytest
from django.utils import timezone

from apps.accounts.models import User
from apps.chat.models import ChatMessage, ChatRoom, ChatRoomMember
from apps.chat.services import send_message
from apps.chat.tests.test_rooms_messages import (
    ROOMS,
    client_for,
    make_room,
    make_user,
    member,
    messages_url,
)

pytestmark = pytest.mark.django_db


def join_url(room_id):
    return f"/api/v1/chat-rooms/{room_id}/members/"


# 전체 채팅방 목록


def test_all_rooms_show_not_joined_first(classroom, me, room):
    friend = member("친구", classroom)
    topic = make_room(classroom, "코딩 테스트", friend, description="문제 풀이")

    data = client_for(me).get(ROOMS, {"tab": "all"}).json()["data"]

    assert data == [
        {
            "id": topic.pk,
            "name": "코딩 테스트",
            "room_type": "topic",
            "description": "문제 풀이",
            "is_joined": False,
            "member_count": 1,
        },
        {
            "id": room.pk,
            "name": "16기 대전 5반 전체",
            "room_type": "all",
            "description": "",
            "is_joined": True,
            "member_count": 2,
        },
    ]


def test_all_rooms_exclude_archived_and_other_class(classroom, other_classroom, me, room):
    make_room(classroom, "닫힌 방", is_archived=True)
    make_room(other_classroom, "다른 반 방")

    data = client_for(me).get(ROOMS, {"tab": "all"}).json()["data"]

    assert [row["id"] for row in data] == [room.pk]


def test_all_rooms_for_root_is_empty(room):
    root = User.objects.create_superuser("root@example.com", "wekey-test-1234", name="루트")

    assert client_for(root).get(ROOMS, {"tab": "all"}).json()["data"] == []


def test_all_rooms_query_count_does_not_grow(classroom, me, room, django_assert_num_queries):
    client = client_for(me)
    for number in range(5):
        make_room(classroom, f"방 {number}", me)

    # 사용자 확인 1 + 방 목록 1
    with django_assert_num_queries(2):
        client.get(ROOMS, {"tab": "all"})


# 참여


def test_join_opens_messages_and_my_list(classroom, me):
    friend = member("친구", classroom)
    topic = make_room(classroom, "코딩 테스트", friend)
    send_message(friend, topic, "먼저 나눈 대화")
    client = client_for(me)
    assert client.get(messages_url(topic.pk)).status_code == 404

    response = client.post(join_url(topic.pk))

    assert response.status_code == 200
    data = response.json()["data"]
    assert (data["id"], data["is_joined"], data["member_count"]) == (topic.pk, True, 2)
    assert client.get(messages_url(topic.pk)).status_code == 200
    mine = {row["id"]: row for row in client.get(ROOMS).json()["data"]}
    # 들어오기 전 대화는 안 읽은 수에 넣지 않는다
    assert mine[topic.pk]["unread_count"] == 0


def test_join_twice_keeps_membership(classroom, me):
    topic = make_room(classroom, "코딩 테스트", me)
    message = ChatMessage.objects.create(room=topic, sender=me, content="안녕")
    ChatRoomMember.objects.filter(room=topic, user=me).update(last_read_message=message)
    before = ChatRoomMember.objects.values().get(room=topic, user=me)

    assert client_for(me).post(join_url(topic.pk)).status_code == 200

    assert ChatRoomMember.objects.values().get(room=topic, user=me) == before


def test_join_archived_room_is_409(classroom, me):
    topic = make_room(classroom, "닫힌 방", is_archived=True)

    response = client_for(me).post(join_url(topic.pk))

    assert response.status_code == 409
    assert response.json()["code"] == "CHAT_ROOM_ARCHIVED"
    assert not ChatRoomMember.objects.filter(room=topic).exists()


@pytest.mark.parametrize("target", ["other_class", "missing", "huge"])
def test_join_unknown_room_is_404(other_classroom, me, target):
    other = make_room(other_classroom, "다른 반 방")
    room_id = {"other_class": other.pk, "missing": 999999, "huge": 2**63}[target]

    assert client_for(me).post(join_url(room_id)).status_code == 404
    assert not ChatRoomMember.objects.filter(room=other).exists()


def test_root_cannot_join(classroom):
    root = User.objects.create_superuser("root@example.com", "wekey-test-1234", name="루트")
    topic = make_room(classroom, "코딩 테스트")

    assert client_for(root).post(join_url(topic.pk)).status_code == 404


def test_join_needs_approval(classroom):
    pending = make_user(
        "대기", classroom, status=User.Status.PENDING, terms_agreed_at=timezone.now()
    )
    topic = make_room(classroom, "코딩 테스트")

    response = client_for(pending).post(join_url(topic.pk))

    assert response.status_code == 403
    assert not ChatRoom.objects.get(pk=topic.pk).members.exists()
