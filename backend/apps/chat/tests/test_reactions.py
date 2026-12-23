"""메시지 이모티콘 달기 · 떼기 · 10개 제한 · 실시간 알림."""

from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from urllib.parse import urlencode

import pytest
from asgiref.sync import async_to_sync
from channels.db import database_sync_to_async
from django.db import connection
from django.utils import timezone

from apps.chat.models import ChatMessage, ChatMessageReaction, ChatRoom
from apps.chat.reactions import REACTION_MAX
from apps.chat.services import send_message
from apps.chat.tests import test_consumer as ws
from apps.chat.tests.test_rooms_messages import client_for, make_room, member, messages_url

pytestmark = pytest.mark.django_db

EMOJIS = "👍 ❤️ 😂 😮 😢 😭 😡 😍 🤔 👀 🎉 👏 🙏 💪 🔥".split()
THUMB, HEART = EMOJIS[:2]


def url(message_id):
    return f"/api/v1/chat-messages/{message_id}/reactions/"


def add(user, message_id, emoji=THUMB):
    return client_for(user).post(url(message_id), {"emoji": emoji})


def remove(user, message_id, emoji=THUMB):
    return client_for(user).delete(url(message_id), QUERY_STRING=urlencode({"emoji": emoji}))


@pytest.fixture
def message(me, room):
    return send_message(me, room, "안녕")


def test_reactions_are_grouped_by_emoji(classroom, me, message):
    friend = member("친구", classroom)
    add(me, message.pk, HEART)
    add(me, message.pk, THUMB)

    response = add(friend, message.pk, HEART)

    expected = [
        {"emoji": HEART, "user_ids": [me.pk, friend.pk]},
        {"emoji": THUMB, "user_ids": [me.pk]},
    ]
    assert response.status_code == 200
    assert response.json()["data"] == {"message_id": message.pk, "reactions": expected}
    # 메시지 목록에도 같은 모양으로 온다
    listed = client_for(me).get(messages_url(message.room_id)).json()["data"]["results"][0]
    assert listed["reactions"] == expected


def test_add_and_remove_are_idempotent(me, message):
    assert add(me, message.pk).status_code == 200
    assert add(me, message.pk).status_code == 200
    assert ChatMessageReaction.objects.count() == 1

    assert remove(me, message.pk).json()["data"]["reactions"] == []
    assert remove(me, message.pk).status_code == 200


def test_remove_keeps_other_users_reaction(classroom, me, message):
    friend = member("친구", classroom)
    add(me, message.pk)
    add(friend, message.pk)

    assert remove(me, message.pk).json()["data"]["reactions"] == [
        {"emoji": THUMB, "user_ids": [friend.pk]}
    ]


def test_limit_is_ten_kinds_per_user_and_message(classroom, me, room, message):
    for emoji in EMOJIS[:REACTION_MAX]:
        assert add(me, message.pk, emoji).status_code == 200

    over = add(me, message.pk, EMOJIS[REACTION_MAX])

    assert REACTION_MAX == 10
    assert (over.status_code, over.json()["code"]) == (400, "CHAT_REACTION_LIMIT")
    # 이미 단 것은 다시 눌러도 막지 않고, 하나 떼면 다른 것을 달 수 있다
    assert add(me, message.pk, THUMB).status_code == 200
    remove(me, message.pk, THUMB)
    assert add(me, message.pk, EMOJIS[REACTION_MAX]).status_code == 200
    # 제한은 사람 · 메시지마다 따로다
    assert add(member("친구", classroom), message.pk).status_code == 200
    assert add(me, send_message(me, room, "다음").pk).status_code == 200


@pytest.mark.parametrize("emoji", ["", "글자", "a", "1", "👍👍", "❤"])
def test_only_one_real_emoji_is_accepted(me, message, emoji):
    assert add(me, message.pk, emoji).status_code == 400
    assert not ChatMessageReaction.objects.exists()


# 피부색 · 이어 붙인 이모지 · 국기 · 키캡 · 가장 긴 것
@pytest.mark.parametrize("emoji", ["👻", "👍🏽", "👨‍👩‍👧‍👦", "🇰🇷", "1️⃣", "👩🏻‍❤️‍💋‍👨🏿", "🏴󠁧󠁢󠁥󠁮󠁧󠁿"])
def test_any_unicode_emoji_can_be_used(me, message, emoji):
    response = add(me, message.pk, emoji)

    assert response.json()["data"]["reactions"] == [{"emoji": emoji, "user_ids": [me.pk]}]
    assert remove(me, message.pk, emoji).json()["data"]["reactions"] == []


@pytest.mark.parametrize("target", ["not_member", "other_class", "missing", "huge"])
def test_message_i_cannot_read_is_404(classroom, other_classroom, me, target):
    writer = member("친구", classroom)
    message_id = {
        "not_member": lambda: (
            ChatMessage.objects.create(
                room=make_room(classroom, "안 들어간 방"), sender=writer, content="비밀"
            ).pk
        ),
        "other_class": lambda: (
            ChatMessage.objects.create(
                room=make_room(other_classroom, "다른 반 방", me), sender=writer, content="비밀"
            ).pk
        ),
        "missing": lambda: 999999,
        "huge": lambda: 2**63,
    }[target]()

    assert add(me, message_id).status_code == 404
    assert remove(me, message_id).status_code == 404


@pytest.mark.parametrize(
    "change", [{"is_hidden": True}, {"deleted_at": timezone.now()}, {"message_type": "system"}]
)
def test_hidden_deleted_system_messages_cannot_be_reacted(me, message, change):
    ChatMessage.objects.filter(pk=message.pk).update(**change)

    response = add(me, message.pk)

    assert (response.status_code, response.json()["code"]) == (400, "CHAT_REACTION_NOT_ALLOWED")


def test_hidden_message_does_not_show_reactions(me, message):
    add(me, message.pk)
    ChatMessage.objects.filter(pk=message.pk).update(is_hidden=True)

    listed = client_for(me).get(messages_url(message.room_id)).json()["data"]["results"][0]

    assert listed["reactions"] == []


def test_archived_room_is_read_only(me, message):
    add(me, message.pk)
    ChatRoom.objects.filter(pk=message.room_id).update(is_archived=True)

    assert add(me, message.pk, HEART).json()["code"] == "CHAT_ROOM_ARCHIVED"
    assert remove(me, message.pk).json()["code"] == "CHAT_ROOM_ARCHIVED"


def test_message_list_query_count_does_not_grow(me, room, django_assert_max_num_queries):
    client = client_for(me)
    for number in range(10):
        add(me, send_message(me, room, f"메시지 {number}").pk)

    # 사용자 · 방 권한 · 메시지 · 반응
    with django_assert_max_num_queries(4):
        client.get(messages_url(room.pk))


@pytest.mark.django_db(transaction=True, serialized_rollback=True)
def test_concurrent_adds_do_not_exceed_the_limit(me, message):
    for emoji in EMOJIS[: REACTION_MAX - 1]:
        add(me, message.pk, emoji)
    candidates = EMOJIS[REACTION_MAX : REACTION_MAX + 4]
    barrier = Barrier(len(candidates))

    def attempt(emoji):
        try:
            barrier.wait(timeout=10)
            return add(me, message.pk, emoji).status_code
        finally:
            connection.close()

    with ThreadPoolExecutor(len(candidates)) as pool:
        codes = sorted(pool.map(attempt, candidates))

    assert codes == [200, 400, 400, 400]
    assert ChatMessageReaction.objects.count() == REACTION_MAX


@pytest.mark.django_db(transaction=True, serialized_rollback=True)
def test_changes_are_sent_to_the_room(classroom, me, message):
    friend = member("친구", classroom)

    async def scenario():
        communicator = await ws.connect(message.room_id, ws.token(friend))
        call = database_sync_to_async
        await call(add)(me, message.pk)
        added = await communicator.receive_json_from()
        # 바뀐 것이 없으면 알리지 않는다
        await call(add)(me, message.pk)
        quiet = await communicator.receive_nothing()
        await call(remove)(me, message.pk)
        removed = await communicator.receive_json_from()
        await communicator.disconnect()
        return added, quiet, removed

    added, quiet, removed = async_to_sync(scenario)()

    event = {
        "type": "chat.reaction",
        "message_id": message.pk,
        "emoji": THUMB,
        "user_id": me.pk,
    }
    assert added == {**event, "added": True}
    assert quiet
    assert removed == {**event, "added": False}
