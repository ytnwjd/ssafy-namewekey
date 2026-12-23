"""메시지에 이모티콘을 달고 떼는 함수. 바뀌면 방의 열린 연결에 알린다."""

import logging

from asgiref.sync import async_to_sync
from channels.layers import get_channel_layer
from django.db import transaction

from apps.chat.consumers import room_group
from apps.chat.models import ChatMessage, ChatMessageReaction
from apps.common.exceptions import BusinessError

logger = logging.getLogger(__name__)

# 한 사람이 한 메시지에 달 수 있는 이모티콘 종류
REACTION_MAX = 10


def _notify(message, emoji, user, added):
    """커밋이 끝난 뒤 방 전체에 바뀐 것 하나만 보낸다.

    전체 목록을 보내면 거의 동시에 단 두 알림의 순서가 바뀔 때 옛 목록이 남는다.
    """

    def send():
        # 알림이 실패해도 저장은 이미 끝났다. 다른 사람은 다시 들어올 때 본다
        try:
            async_to_sync(get_channel_layer().group_send)(
                room_group(message.room_id),
                {
                    "type": "chat.reaction",
                    "message_id": message.pk,
                    "emoji": emoji,
                    "user_id": user.pk,
                    "added": added,
                },
            )
        except Exception:
            logger.exception("채팅 이모티콘 알림 실패 message_id=%s", message.pk)

    transaction.on_commit(send)


@transaction.atomic
def set_reaction(user, message_id, emoji, added):
    """이모티콘을 달거나(added=True) 뗀다. 참여 중인 방의 메시지가 아니면 None.

    - 이미 그 상태면 아무것도 바꾸지 않고 알리지도 않는다.
    - 메시지 행을 잠가서 한 사람이 동시에 여러 개를 달아도 10개를 넘지 않는다.
    """
    message = (
        ChatMessage.objects.select_for_update(no_key=True, of=("self",))
        .select_related("room")
        .filter(pk=message_id, room__classroom_id=user.classroom_id, room__members__user=user)
        .first()
    )
    if message is None:
        return None

    if message.room.is_archived:
        raise BusinessError("CHAT_ROOM_ARCHIVED", "닫힌 채팅방이라 이모티콘을 바꿀 수 없어요.", 400)

    mine = message.reactions.filter(user=user)

    if not added:
        deleted, _ = mine.filter(emoji=emoji).delete()
        if deleted:
            _notify(message, emoji, user, added=False)
        return message

    is_system = message.message_type == ChatMessage.MessageType.SYSTEM
    if is_system or message.is_hidden or message.deleted_at is not None:
        raise BusinessError(
            "CHAT_REACTION_NOT_ALLOWED", "이 메시지에는 이모티콘을 달 수 없어요.", 400
        )

    if mine.filter(emoji=emoji).exists():
        return message

    if mine.count() >= REACTION_MAX:
        raise BusinessError(
            "CHAT_REACTION_LIMIT",
            f"한 메시지에 이모티콘은 {REACTION_MAX}개까지 달 수 있어요.",
            400,
        )

    ChatMessageReaction.objects.create(message=message, user=user, emoji=emoji)
    _notify(message, emoji, user, added=True)
    return message
