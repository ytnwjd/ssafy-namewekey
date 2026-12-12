"""안 읽은 메시지 수 · 읽음 처리."""

import threading
from datetime import timedelta

import pytest
from django.db import connection, transaction
from django.utils import timezone

from apps.chat.models import ChatMessage, ChatRoomMember
from apps.chat.services import move_last_read, send_message
from apps.chat.tests.test_rooms_messages import ROOMS, client_for, make_room, make_user, member

pytestmark = pytest.mark.django_db


def read_url(room_id):
    return f"/api/v1/chat-rooms/{room_id}/read/"


def unread_of(user, room_id):
    rows = client_for(user).get(ROOMS).json()["data"]
    return next(row["unread_count"] for row in rows if row["id"] == room_id)


# classroom · other_classroom · me · room fixture는 conftest.py에 있다


@pytest.fixture
def friend(classroom):
    return member("친구", classroom)


def test_counts_messages_from_others(me, friend, room):
    send_message(friend, room, "하나")
    send_message(friend, room, "둘")

    assert unread_of(me, room.pk) == 2
    assert unread_of(friend, room.pk) == 0


def test_sending_marks_earlier_messages_read(me, friend, room):
    send_message(friend, room, "하나")
    send_message(me, room, "답장")
    send_message(friend, room, "둘")

    assert unread_of(me, room.pk) == 1


def test_hidden_deleted_and_system_messages_are_not_counted(me, friend, room):
    send_message(friend, room, "보임")
    hidden = send_message(friend, room, "숨김")
    deleted = send_message(friend, room, "삭제")
    ChatMessage.objects.filter(pk=hidden.pk).update(is_hidden=True)
    ChatMessage.objects.filter(pk=deleted.pk).update(deleted_at=timezone.now())
    ChatMessage.objects.create(
        room=room, sender=None, content="입장", message_type=ChatMessage.MessageType.SYSTEM
    )

    assert unread_of(me, room.pk) == 1


def test_messages_before_joining_are_not_counted(classroom, me, friend):
    topic = make_room(classroom, "코테 스터디", friend)
    send_message(friend, topic, "들어오기 전")
    newcomer = ChatRoomMember.objects.create(room=topic, user=me)
    ChatRoomMember.objects.filter(pk=newcomer.pk).update(
        created_at=timezone.now() + timedelta(seconds=1)
    )
    ChatMessage.objects.filter(room=topic).update(created_at=timezone.now())

    assert unread_of(me, topic.pk) == 0


def test_read_moves_forward_only(me, friend, room):
    first = send_message(friend, room, "하나")
    second = send_message(friend, room, "둘")
    send_message(friend, room, "셋")
    client = client_for(me)

    response = client.put(read_url(room.pk), {"message_id": second.pk}, format="json")
    assert response.status_code == 200
    assert response.json()["data"] == {"unread_count": 1}

    # 늦게 도착한 옛 요청은 읽은 위치를 뒤로 돌리지 않는다
    response = client.put(read_url(room.pk), {"message_id": first.pk}, format="json")
    assert response.json()["data"] == {"unread_count": 1}
    assert ChatRoomMember.objects.get(room=room, user=me).last_read_message_id == second.pk


def test_read_only_my_membership(me, friend, room):
    message = send_message(friend, room, "하나")
    client_for(me).put(read_url(room.pk), {"message_id": message.pk}, format="json")

    assert unread_of(me, room.pk) == 0
    assert ChatRoomMember.objects.get(room=room, user=friend).last_read_message_id == message.pk


def test_message_of_other_room_is_404(classroom, me, friend, room):
    topic = make_room(classroom, "코테 스터디", me, friend)
    other = send_message(friend, topic, "다른 방")

    response = client_for(me).put(read_url(room.pk), {"message_id": other.pk}, format="json")

    assert response.status_code == 404
    assert response.json()["code"] == "CHAT_MESSAGE_NOT_FOUND"


@pytest.mark.parametrize("target", ["other_class", "not_member", "missing"])
def test_room_i_cannot_read_is_404(classroom, other_classroom, me, room, target):
    if target == "other_class":
        room_id = make_room(other_classroom, "남의 방").pk
    elif target == "not_member":
        room_id = make_room(classroom, "안 들어간 방").pk
    else:
        room_id = 2**63

    response = client_for(me).put(read_url(room_id), {"message_id": 1}, format="json")

    assert response.status_code == 404


@pytest.mark.parametrize("body", [{}, {"message_id": 0}, {"message_id": "abc"}])
def test_invalid_body_is_400(me, room, body):
    response = client_for(me).put(read_url(room.pk), body, format="json")

    assert response.status_code == 400


def test_needs_approval(classroom, room):
    pending = make_user("대기", classroom, status="pending")

    response = client_for(pending).put(read_url(room.pk), {"message_id": 1}, format="json")

    assert response.status_code == 403


def test_room_list_query_count_does_not_grow(
    classroom, me, friend, room, django_assert_max_num_queries
):
    for index in range(3):
        topic = make_room(classroom, f"방{index}", me, friend)
        send_message(friend, topic, "안녕")

    with django_assert_max_num_queries(6):
        client_for(me).get(ROOMS)


# 다른 연결(스레드)이 데이터를 봐야 해서 실제로 커밋한다. 마이그레이션 시드는 끝나고 되살린다
@pytest.mark.django_db(transaction=True, serialized_rollback=True)
def test_concurrent_old_read_waits_and_does_not_move_back(me, friend, room):
    """두 읽음 요청이 동시에 오면 늦게 커밋되는 옛 id가 위치를 되돌리지 않는다.

    PostgreSQL은 조건부 UPDATE가 잠금을 기다린 뒤 새 행으로 조건을 다시 본다.
    """
    old = send_message(friend, room, "하나")
    new = send_message(friend, room, "둘")
    holding = threading.Event()
    release = threading.Event()
    errors = []

    def newer():
        try:
            with transaction.atomic():
                move_last_read(me, room, new.pk)
                holding.set()
                release.wait(5)
        except Exception as error:  # pragma: no cover - 실패 원인을 테스트에 남긴다
            errors.append(error)
        finally:
            connection.close()

    def older():
        try:
            with transaction.atomic():
                move_last_read(me, room, old.pk)
        except Exception as error:  # pragma: no cover
            errors.append(error)
        finally:
            connection.close()

    first = threading.Thread(target=newer)
    first.start()
    assert holding.wait(5)
    second = threading.Thread(target=older)
    second.start()
    # 옛 요청이 행 잠금을 기다리는 동안 새 요청을 커밋한다
    second.join(0.3)
    assert second.is_alive()
    release.set()
    first.join(5)
    second.join(5)

    assert errors == []
    assert ChatRoomMember.objects.get(room=room, user=me).last_read_message_id == new.pk
