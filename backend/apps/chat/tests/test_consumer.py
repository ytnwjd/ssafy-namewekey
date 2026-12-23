"""채팅 WebSocket 연결 · 송수신.

consumer는 다른 스레드에서 DB를 쓰므로 transaction=True로 실제로 저장한 데이터를 쓴다.
serialized_rollback은 다른 동시성 테스트와 같이 돌 때 content type이 겹치지 않게 맞춘다.
테스트에서는 Redis 대신 메모리 channel layer를 쓴다.
"""

import json

import pytest
from asgiref.sync import async_to_sync
from channels.db import database_sync_to_async
from channels.layers import channel_layers
from channels.routing import URLRouter
from channels.testing import WebsocketCommunicator
from django.core.cache import cache
from django.utils import timezone
from rest_framework_simplejwt.tokens import AccessToken

from apps.accounts.models import Classroom, User
from apps.chat.models import ChatMessage, ChatOutbox, ChatRoom
from apps.chat.rate_limit import MAX_PER_WINDOW
from apps.chat.routing import websocket_urlpatterns
from apps.chat.services import ensure_default_room, join_default_rooms
from apps.common.models import BannedWord

pytestmark = pytest.mark.django_db(transaction=True, serialized_rollback=True)

application = URLRouter(websocket_urlpatterns)


@pytest.fixture(autouse=True)
def memory_layer(settings):
    settings.CHANNEL_LAYERS = {"default": {"BACKEND": "channels.layers.InMemoryChannelLayer"}}
    channel_layers.backends.clear()
    yield
    channel_layers.backends.clear()


@pytest.fixture
def classroom():
    classroom, _ = Classroom.objects.get_or_create(
        cohort=16, region="대전", class_number=5, defaults={"name": "16기 대전 5반"}
    )
    return classroom


def make_user(name, classroom=None, join=True, **kwargs):
    kwargs.setdefault("terms_agreed_at", timezone.now())
    kwargs.setdefault("status", User.Status.APPROVED)
    user = User.objects.create_user(
        f"{name}@example.com", "wekey-test-1234", name=name, classroom=classroom, **kwargs
    )
    if join:
        join_default_rooms(user)
    return user


@pytest.fixture
def room(classroom):
    return ensure_default_room(classroom)


def token(user):
    return str(AccessToken.for_user(user))


async def connect(room_id, access=None, *, ready=True):
    """연결한다. ready면 받아 줬다는 chat.ready까지 받고, 아니면 거절(close)을 기다리게 둔다."""
    query = f"?token={access}" if access else ""
    communicator = WebsocketCommunicator(application, f"/ws/chat/{room_id}/{query}")
    connected, _ = await communicator.connect()
    assert connected
    if ready:
        assert await communicator.receive_json_from() == {"type": "chat.ready"}
    return communicator


def run(scenario):
    """async 시나리오를 동기 테스트에서 돌린다."""
    return async_to_sync(scenario)()


# 연결


@pytest.mark.parametrize("access", [None, "not-a-token"])
def test_without_valid_token_is_closed_4401(room, access):
    async def scenario():
        communicator = await connect(room.pk, access, ready=False)
        closed = await communicator.receive_output()
        await communicator.disconnect()
        return closed

    assert run(scenario) == {"type": "websocket.close", "code": 4401}


def test_inactive_user_is_closed_4401(classroom, room):
    user = make_user("정지", classroom, is_active=False)

    async def scenario():
        communicator = await connect(room.pk, token(user), ready=False)
        closed = await communicator.receive_output()
        await communicator.disconnect()
        return closed

    assert run(scenario)["code"] == 4401


@pytest.mark.parametrize("case", ["pending", "not_member", "other_class", "missing"])
def test_forbidden_connections_are_closed_4403(classroom, room, case):
    other = Classroom.objects.create(cohort=16, region="서울", class_number=1, name="16기 서울 1반")
    if case == "pending":
        user, room_id = make_user("대기", classroom, status=User.Status.PENDING), room.pk
    elif case == "not_member":
        user, room_id = make_user("밖", classroom, join=False), room.pk
    elif case == "other_class":
        user, room_id = make_user("남", other), room.pk
    else:
        user, room_id = make_user("나", classroom), 999999

    async def scenario():
        communicator = await connect(room_id, token(user), ready=False)
        closed = await communicator.receive_output()
        await communicator.disconnect()
        return closed

    assert run(scenario)["code"] == 4403


def test_rejected_connection_gets_no_ready(room):
    async def scenario():
        communicator = await connect(room.pk, "not-a-token", ready=False)
        first = await communicator.receive_output()
        await communicator.disconnect()
        return first

    # 거절된 연결은 chat.ready 없이 바로 닫힌다
    assert run(scenario)["type"] == "websocket.close"


# 송수신


def test_message_is_saved_and_sent_to_everyone_in_room(classroom, room):
    me = make_user("나", classroom)
    friend = make_user("친구", classroom)

    async def scenario():
        mine = await connect(room.pk, token(me))
        theirs = await connect(room.pk, token(friend))
        await mine.send_json_to({"type": "chat.send", "content": " 안녕 ", "client_id": "c-1"})
        received = (await mine.receive_json_from(), await theirs.receive_json_from())
        await mine.disconnect()
        await theirs.disconnect()
        return received

    for event in run(scenario):
        assert event["type"] == "chat.message"
        assert event["client_id"] == "c-1"
        assert event["message"]["content"] == "안녕"
        assert event["message"]["sender"] == {"id": me.pk, "name": "나", "profile_image": ""}

    message = ChatMessage.objects.get()
    assert (message.room_id, message.sender_id, message.content) == (room.pk, me.pk, "안녕")
    assert ChatOutbox.objects.count() == 1


def test_other_rooms_do_not_receive(classroom, room):
    me = make_user("나", classroom)
    topic = ChatRoom.objects.create(classroom=classroom, name="주제방", room_type="topic")
    topic.members.create(user=me)

    async def scenario():
        here = await connect(room.pk, token(me))
        there = await connect(topic.pk, token(me))
        await here.send_json_to({"type": "chat.send", "content": "여기만"})
        await here.receive_json_from()
        nothing = await there.receive_nothing()
        await here.disconnect()
        await there.disconnect()
        return nothing

    assert run(scenario) is True


def test_banned_word_error_goes_only_to_sender(classroom, room):
    BannedWord.objects.create(word="바보")
    me = make_user("나", classroom)
    friend = make_user("친구", classroom)

    async def scenario():
        mine = await connect(room.pk, token(me))
        theirs = await connect(room.pk, token(friend))
        await mine.send_json_to({"type": "chat.send", "content": "바보", "client_id": "c-2"})
        error = await mine.receive_json_from()
        nothing = await theirs.receive_nothing()
        await mine.disconnect()
        await theirs.disconnect()
        return error, nothing

    error, nothing = run(scenario)
    assert error == {
        "type": "chat.error",
        "code": "BANNED_WORD_INCLUDED",
        "message": "쓸 수 없는 단어가 있어요: 바보",
        "details": {"word": "바보"},
        "client_id": "c-2",
    }
    assert nothing is True
    assert not ChatMessage.objects.exists()


# 연결 중 권한 변경


@pytest.mark.parametrize(
    ("change", "code"),
    [
        ({"is_active": False}, 4401),
        ({"status": User.Status.PENDING}, 4403),
        ("leave_room", 4403),
    ],
)
def test_lost_permission_closes_on_next_send(classroom, room, change, code):
    me = make_user("나", classroom)
    friend = make_user("친구", classroom)

    @database_sync_to_async
    def revoke():
        if change == "leave_room":
            room.members.filter(user=me).delete()
        else:
            User.objects.filter(pk=me.pk).update(**change)

    async def scenario():
        mine = await connect(room.pk, token(me))
        theirs = await connect(room.pk, token(friend))
        await revoke()
        await mine.send_json_to({"type": "chat.send", "content": "아직 돼?"})
        closed = await mine.receive_output()
        # 닫힌 뒤에는 방 메시지도 받지 않는다
        await theirs.send_json_to({"type": "chat.send", "content": "안녕"})
        await theirs.receive_json_from()
        nothing = await mine.receive_nothing()
        await theirs.disconnect()
        return closed, nothing

    closed, nothing = run(scenario)
    assert closed == {"type": "websocket.close", "code": code}
    assert nothing is True
    assert list(ChatMessage.objects.values_list("content", flat=True)) == ["안녕"]


@pytest.mark.parametrize(
    ("change", "code"),
    [
        ("deactivate", 4401),
        ("reject", 4403),
        ("move_class", 4403),
        ("leave_room", 4403),
        ("delete_user", 4401),
    ],
)
def test_lost_permission_closes_listening_connection(classroom, room, change, code):
    """보내지 않고 받기만 하는 연결도 권한이 사라지면 바로 닫힌다."""
    me = make_user("나", classroom)
    friend = make_user("친구", classroom)
    other = Classroom.objects.create(cohort=16, region="서울", class_number=1, name="16기 서울 1반")

    @database_sync_to_async
    def revoke():
        user = User.objects.get(pk=me.pk)
        if change == "deactivate":
            user.is_active = False
            user.save(update_fields=["is_active"])
        elif change == "reject":
            user.status = User.Status.REJECTED
            user.save()
        elif change == "move_class":
            user.classroom = other
            user.save(update_fields=["classroom"])
        elif change == "leave_room":
            room.members.filter(user=me).delete()
        else:
            user.delete()

    async def scenario():
        mine = await connect(room.pk, token(me))
        theirs = await connect(room.pk, token(friend))
        await revoke()
        closed = await mine.receive_output()
        # 닫힌 뒤에는 방 메시지도 받지 않는다
        await theirs.send_json_to({"type": "chat.send", "content": "안녕"})
        await theirs.receive_json_from()
        nothing = await mine.receive_nothing()
        await theirs.disconnect()
        return closed, nothing

    closed, nothing = run(scenario)
    assert closed == {"type": "websocket.close", "code": code}
    assert nothing is True


def test_unrelated_save_keeps_listening_connection(classroom, room):
    """권한과 상관없는 저장 (로그인 시각 · 한 줄 소개)이나 다른 사람의 변경으로는 닫히지 않는다."""
    me = make_user("나", classroom)
    friend = make_user("친구", classroom)
    stranger = make_user("남", classroom)

    @database_sync_to_async
    def touch():
        user = User.objects.get(pk=me.pk)
        user.last_login = timezone.now()
        user.save(update_fields=["last_login"])
        user.headline = "안녕하세요"
        user.save(update_fields=["headline", "updated_at"])
        User.objects.get(pk=stranger.pk).delete()

    async def scenario():
        mine = await connect(room.pk, token(me))
        theirs = await connect(room.pk, token(friend))
        await touch()
        await theirs.send_json_to({"type": "chat.send", "content": "안녕"})
        await theirs.receive_json_from()
        received = await mine.receive_json_from()
        await mine.disconnect()
        await theirs.disconnect()
        return received

    assert run(scenario)["message"]["content"] == "안녕"


def test_still_allowed_connection_stays_open_on_recheck(classroom, room):
    """권한이 그대로면 알림을 받아도 연결을 유지한다 (예: 같은 반 안에서 반만 다시 저장)."""
    me = make_user("나", classroom)

    @database_sync_to_async
    def resave():
        User.objects.get(pk=me.pk).save()

    async def scenario():
        mine = await connect(room.pk, token(me))
        await resave()
        nothing = await mine.receive_nothing()
        await mine.send_json_to({"type": "chat.send", "content": "그대로"})
        received = await mine.receive_json_from()
        await mine.disconnect()
        return nothing, received

    nothing, received = run(scenario)
    assert nothing is True
    assert received["message"]["content"] == "그대로"


def test_archived_room_keeps_connection_but_rejects_send(classroom, room):
    me = make_user("나", classroom)

    @database_sync_to_async
    def archive():
        ChatRoom.objects.filter(pk=room.pk).update(is_archived=True)

    async def scenario():
        communicator = await connect(room.pk, token(me))
        await archive()
        await communicator.send_json_to({"type": "chat.send", "content": "닫혔어?"})
        error = await communicator.receive_json_from()
        await communicator.disconnect()
        return error

    assert run(scenario)["code"] == "CHAT_ROOM_ARCHIVED"
    assert not ChatMessage.objects.exists()


@pytest.mark.parametrize(
    "payload",
    [{"type": "chat.delete", "id": 1}, {"content": "타입 없음"}, {"type": "chat.send"}, [1, 2]],
)
def test_invalid_requests_get_error(classroom, room, payload):
    me = make_user("나", classroom)

    async def scenario():
        communicator = await connect(room.pk, token(me))
        await communicator.send_json_to(payload)
        error = await communicator.receive_json_from()
        await communicator.disconnect()
        return error

    error = run(scenario)
    assert (error["type"], error["code"]) == ("chat.error", "INVALID_MESSAGE")
    assert not ChatMessage.objects.exists()


# 조작한 요청 · 도배


def exchange(user, room, frames):
    """한 연결로 frames(bytes면 바이너리)를 차례로 보내고 받은 응답을 모은다."""

    async def scenario():
        communicator = await connect(room.pk, token(user))
        received = []
        for frame in frames:
            field = "bytes_data" if isinstance(frame, bytes) else "text_data"
            await communicator.send_to(**{field: frame})
            received.append(await communicator.receive_json_from())
        await communicator.disconnect()
        return received

    return run(scenario)


def chat_frame(content, client_id=None):
    return json.dumps({"type": "chat.send", "content": content, "client_id": client_id})


@pytest.mark.parametrize(
    "frame",
    [
        "{{{",
        "[" * 100_000,
        b"\x00\xff",
        chat_frame("a\x00b"),
        chat_frame("a\ud800b"),
        chat_frame({"a": 1}),
    ],
    ids=["broken_json", "deep_json", "binary", "nul", "surrogate", "object"],
)
def test_malformed_frame_is_rejected_and_connection_stays(classroom, room, frame):
    user = make_user("나", classroom)

    rejected, sent = exchange(user, room, [frame, chat_frame("정상 메시지")])

    assert (rejected["type"], rejected["code"]) == ("chat.error", "INVALID_MESSAGE")
    assert sent["message"]["content"] == "정상 메시지"
    assert ChatMessage.objects.count() == 1


def test_unsendable_client_id_is_dropped(classroom, room):
    [sent] = exchange(make_user("나", classroom), room, [chat_frame("안녕", "\ud800")])

    assert sent["client_id"] is None


def test_non_utf8_query_is_closed_4401(room):
    async def scenario():
        communicator = WebsocketCommunicator(application, f"/ws/chat/{room.pk}/")
        communicator.scope["query_string"] = b"token=\xff"
        await communicator.connect()
        closed = await communicator.receive_output()
        await communicator.disconnect()
        return closed

    assert run(scenario)["code"] == 4401


def test_flood_is_limited_per_user(classroom, room, monkeypatch):
    monkeypatch.setattr("apps.chat.rate_limit.time.time", lambda: 1000.0)
    cache.clear()
    me, friend = make_user("나", classroom), make_user("친구", classroom)

    received = exchange(me, room, [chat_frame(f"도배 {i}") for i in range(MAX_PER_WINDOW + 3)])

    assert [item["type"] for item in received] == (
        ["chat.message"] * MAX_PER_WINDOW + ["chat.error"] * 3
    )
    assert received[-1]["code"] == "CHAT_RATE_LIMITED"
    assert ChatMessage.objects.count() == MAX_PER_WINDOW
    # 다시 연결해도 이어서 세고, 다른 사람은 막지 않는다
    assert exchange(me, room, [chat_frame("또")])[0]["code"] == "CHAT_RATE_LIMITED"
    assert exchange(friend, room, [chat_frame("안녕")])[0]["type"] == "chat.message"

    # 시간이 지나면 다시 보낼 수 있다
    monkeypatch.setattr("apps.chat.rate_limit.time.time", lambda: 1010.0)
    assert exchange(me, room, [chat_frame("다시")])[0]["type"] == "chat.message"
