"""채팅방 목록 · 이전 메시지 · 메시지 저장 · 반 전체방 자동 참여."""

import importlib
from types import SimpleNamespace

import pytest
from django.apps import apps
from django.db import connection
from django.utils import timezone
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import AccessToken

from apps.accounts.models import Classroom, User
from apps.chat.models import ChatMessage, ChatOutbox, ChatRoom, ChatRoomMember
from apps.chat.services import ensure_default_room, join_default_rooms, send_message
from apps.common.exceptions import BusinessError
from apps.common.models import BannedWord

pytestmark = pytest.mark.django_db

ROOMS = "/api/v1/chat-rooms/"


def messages_url(room_id):
    return f"/api/v1/chat-rooms/{room_id}/messages/"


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


def member(name, classroom):
    """반 전체방에 들어간 승인 사용자."""
    user = make_user(name, classroom)
    join_default_rooms(user)
    return user


@pytest.fixture
def me(classroom):
    return member("나", classroom)


@pytest.fixture
def room(me, classroom):
    return ensure_default_room(classroom)


def make_room(classroom, name, *users, **kwargs):
    kwargs.setdefault("room_type", ChatRoom.RoomType.TOPIC)
    room = ChatRoom.objects.create(classroom=classroom, name=name, **kwargs)
    for user in users:
        ChatRoomMember.objects.create(room=room, user=user)
    return room


# 반 전체방


def test_default_room_is_created_once_per_class(classroom):
    first = ensure_default_room(classroom)
    second = ensure_default_room(classroom)

    assert first.pk == second.pk
    assert (first.name, first.room_type, first.is_default) == ("16기 대전 5반 전체", "all", True)


def test_join_default_rooms_is_idempotent(me, room):
    join_default_rooms(me)

    assert ChatRoomMember.objects.filter(room=room, user=me).count() == 1


def test_root_without_class_joins_nothing():
    root = User.objects.create_superuser("root@example.com", "wekey-test-1234", name="루트")

    join_default_rooms(root)

    assert not ChatRoomMember.objects.exists()


def test_signup_approval_joins_class_room(classroom):
    root = User.objects.create_superuser("root@example.com", "wekey-test-1234", name="루트")
    applicant = make_user("신청", classroom, status=User.Status.PENDING)

    response = client_for(root).post(
        f"/api/v1/admin/signup-requests/{applicant.pk}/decision/", {"decision": "approve"}
    )

    assert response.status_code == 200
    room = ChatRoom.objects.get(classroom=classroom, is_default=True)
    assert ChatRoomMember.objects.filter(room=room, user=applicant).exists()


def test_backfill_migration_creates_rooms_and_members(classroom, other_classroom):
    backfill = importlib.import_module("apps.chat.migrations.0002_backfill_default_rooms").backfill
    approved = make_user("승인", classroom)
    make_user("대기", classroom, status=User.Status.PENDING)
    make_user("정지", classroom, is_active=False)
    schema_editor = SimpleNamespace(connection=connection)

    backfill(apps, schema_editor)
    backfill(apps, schema_editor)

    assert ChatRoom.objects.filter(is_default=True).count() == 2
    room = ChatRoom.objects.get(classroom=classroom)
    assert list(room.members.values_list("user_id", flat=True)) == [approved.pk]


# 채팅방 목록


def test_room_list_shows_my_rooms_with_last_message(classroom, me, room):
    friend = member("친구", classroom)
    send_message(friend, room, "안녕")
    send_message(me, room, "반가워")

    data = client_for(me).get(ROOMS).json()["data"]

    assert data == [
        {
            "id": room.pk,
            "name": "16기 대전 5반 전체",
            "room_type": "all",
            "description": "",
            "is_default": True,
            "last_message_at": data[0]["last_message_at"],
            "last_message": {
                "id": ChatMessage.objects.latest("id").pk,
                "content": "반가워",
                "sender_name": "나",
                "created_at": data[0]["last_message"]["created_at"],
            },
            "member_count": 2,
            # 내가 마지막에 보냈으니 앞 메시지도 읽은 것
            "unread_count": 0,
        }
    ]
    assert data[0]["last_message_at"] is not None


def test_room_list_order_and_filters(classroom, other_classroom, me, room):
    quiet = make_room(classroom, "조용한 방", me)
    busy = make_room(classroom, "바쁜 방", me)
    make_room(classroom, "안 들어간 방")
    make_room(classroom, "닫힌 방", me, is_archived=True)
    make_room(other_classroom, "다른 반 방", me)
    send_message(me, room, "먼저")
    send_message(me, busy, "나중")

    names = [row["name"] for row in client_for(me).get(ROOMS).json()["data"]]

    assert names == ["바쁜 방", "16기 대전 5반 전체", quiet.name]


def test_room_list_hides_content_of_hidden_last_message(me, room):
    message = send_message(me, room, "숨길 말")
    ChatMessage.objects.filter(pk=message.pk).update(is_hidden=True)

    data = client_for(me).get(ROOMS).json()["data"]

    assert data[0]["last_message"]["content"] is None


def test_room_list_for_root_is_empty():
    root = User.objects.create_superuser("root@example.com", "wekey-test-1234", name="루트")

    assert client_for(root).get(ROOMS).json()["data"] == []


def test_room_list_needs_approval(classroom):
    pending = make_user("대기", classroom, status=User.Status.PENDING)

    response = client_for(pending).get(ROOMS)

    assert response.status_code == 403
    assert response.json()["code"] == "ACCOUNT_NOT_APPROVED"


# 이전 메시지


def test_messages_are_newest_first_with_cursor(me, room):
    for number in range(35):
        send_message(me, room, f"메시지 {number}")
    client = client_for(me)

    first = client.get(messages_url(room.pk)).json()["data"]
    second = client.get(first["next"]).json()["data"]

    assert [m["content"] for m in first["results"][:2]] == ["메시지 34", "메시지 33"]
    assert len(first["results"]) == 30
    assert [m["content"] for m in second["results"]] == [f"메시지 {n}" for n in range(4, -1, -1)]
    assert second["next"] is None


def test_message_fields(me, room):
    message = send_message(me, room, "  앞뒤 공백은 지운다  ")

    result = client_for(me).get(messages_url(room.pk)).json()["data"]["results"][0]

    assert result == {
        "id": message.pk,
        "room_id": room.pk,
        "message_type": "text",
        "content": "앞뒤 공백은 지운다",
        "is_hidden": False,
        "is_deleted": False,
        "sender": {"id": me.pk, "name": "나", "profile_image": ""},
        "reactions": [],
        "created_at": result["created_at"],
    }


def test_hidden_and_deleted_messages_have_no_content(me, room):
    hidden = send_message(me, room, "숨김")
    deleted = send_message(me, room, "삭제")
    ChatMessage.objects.filter(pk=hidden.pk).update(is_hidden=True)
    ChatMessage.objects.filter(pk=deleted.pk).update(deleted_at=timezone.now())

    results = client_for(me).get(messages_url(room.pk)).json()["data"]["results"]

    assert [(m["content"], m["is_hidden"], m["is_deleted"]) for m in results] == [
        (None, False, True),
        (None, True, False),
    ]


def test_withdrawn_sender_is_null(classroom, me, room):
    friend = member("탈퇴", classroom)
    send_message(friend, room, "안녕")
    friend.delete()

    result = client_for(me).get(messages_url(room.pk)).json()["data"]["results"][0]

    assert result["sender"] is None


@pytest.mark.parametrize("target", ["not_member", "other_class", "missing", "huge"])
def test_messages_of_room_i_cannot_read_get_404(classroom, other_classroom, me, room, target):
    room_id = {
        "not_member": lambda: make_room(classroom, "안 들어간 방").pk,
        "other_class": lambda: make_room(other_classroom, "다른 반 방", me).pk,
        "missing": lambda: 999999,
        "huge": lambda: 2**63,
    }[target]()

    response = client_for(me).get(messages_url(room_id))

    assert response.status_code == 404


# 메시지 저장


def test_send_message_writes_outbox_without_content(me, room):
    message = send_message(me, room, "비밀 이야기")

    outbox = ChatOutbox.objects.get()
    envelope = outbox.envelope
    assert (outbox.topic, outbox.event_type, outbox.message_key, outbox.status) == (
        "chat.events",
        "chat.message.created",
        str(room.pk),
        "pending",
    )
    assert str(outbox.event_id) == envelope["event_id"]
    assert (envelope["schema_version"], envelope["source"]) == (1, "django")
    assert envelope["occurred_at"].endswith("Z") and len(envelope["occurred_at"]) == 24
    assert envelope["payload"] == {
        "message_id": str(message.pk),
        "room_id": str(room.pk),
        "class_id": str(room.classroom_id),
        "sender_id": str(me.pk),
        "room_type": "all",
        "room_name": "16기 대전 5반 전체",
    }
    assert "비밀" not in str(envelope)
    room.refresh_from_db()
    assert room.last_message_at == message.created_at


def test_last_message_at_never_moves_back(me, room):
    # 나중에 쓴 메시지가 먼저 커밋돼서 방 시각이 이미 더 최신인 경우
    later = timezone.now() + timezone.timedelta(minutes=1)
    ChatRoom.objects.filter(pk=room.pk).update(last_message_at=later)

    send_message(me, room, "늦게 커밋된 메시지")

    room.refresh_from_db()
    assert room.last_message_at == later


@pytest.mark.parametrize("content", ["", "   ", None, 3, "가" * 1001])
def test_invalid_content_is_rejected(me, room, content):
    with pytest.raises(BusinessError) as error:
        send_message(me, room, content)

    assert error.value.code == "INVALID_MESSAGE"
    assert not ChatMessage.objects.exists() and not ChatOutbox.objects.exists()


def test_1000_characters_are_allowed(me, room):
    assert send_message(me, room, "가" * 1000).content == "가" * 1000


def test_banned_word_blocks_message(other_classroom, me, room):
    BannedWord.objects.create(word="바보")
    BannedWord.objects.create(word="다른반말", classroom=other_classroom)

    assert send_message(me, room, "다른반말").content == "다른반말"
    with pytest.raises(BusinessError) as error:
        send_message(me, room, "너 바 보")

    assert (error.value.code, error.value.details) == ("BANNED_WORD_INCLUDED", {"word": "바보"})
    assert ChatMessage.objects.count() == 1 and ChatOutbox.objects.count() == 1


def test_archived_room_is_read_only(me, room):
    ChatRoom.objects.filter(pk=room.pk).update(is_archived=True)
    room.refresh_from_db()

    with pytest.raises(BusinessError) as error:
        send_message(me, room, "안녕")

    assert error.value.code == "CHAT_ROOM_ARCHIVED"
