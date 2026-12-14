"""채팅방을 만들고 메시지를 저장하는 함수."""

import uuid
from datetime import UTC

from django.db import transaction
from django.db.models import Count, IntegerField, OuterRef, Q, Subquery, Value
from django.db.models.functions import Coalesce
from django.utils import timezone

from apps.chat.models import ChatMessage, ChatOutbox, ChatRoom, ChatRoomMember
from apps.common.banned_words import check_banned_words
from apps.common.exceptions import BusinessError

# 메시지 본문 최대 길이 (앞뒤 공백을 뺀 뒤)
MESSAGE_MAX = 1000

# Kafka 메시지 설계
CHAT_TOPIC = "chat.events"
MESSAGE_CREATED = "chat.message.created"
ENVELOPE_SOURCE = "django"
SCHEMA_VERSION = 1


def default_room_name(classroom):
    """반 전체방 이름. 예: "16기 대전 5반 전체" (방 이름은 50자까지)."""
    return f"{classroom.name} 전체"[:50]


def ensure_default_room(classroom):
    """반 전체방을 돌려준다. 없으면 만든다.

    두 명이 동시에 승인돼도 방이 하나만 생기도록 (반, 이름) unique에 맡긴다.
    """
    room, _ = ChatRoom.objects.get_or_create(
        classroom=classroom,
        name=default_room_name(classroom),
        defaults={"room_type": ChatRoom.RoomType.ALL, "is_default": True},
    )
    return room


def join_default_rooms(user):
    """승인된 사용자를 자기 반의 기본 방(반 전체방)에 넣는다. 반이 없으면(루트) 하지 않는다."""
    if user.classroom_id is None:
        return

    # 승인이 반 전체방보다 먼저 와도 방이 있도록 먼저 만든다
    ensure_default_room(user.classroom)

    # 나중에 기본 방이 더 생겨도 같은 함수로 모두 들어가게 is_default로 고른다
    rooms = ChatRoom.objects.filter(
        classroom_id=user.classroom_id, is_default=True, is_archived=False
    )
    for room in rooms:
        ChatRoomMember.objects.get_or_create(room=room, user=user)


def member_room(user, room_id):
    """사용자가 참여 중인 방. 다른 반 방 · 참여 안 한 방 · 없는 방이면 None."""
    if user.classroom_id is None:
        return None

    # 반 · 참여 여부를 한 쿼리로 같이 거른다. 어느 조건에 걸렸는지는 밖에 알리지 않는다
    return (
        ChatRoom.objects.select_related("classroom")
        .filter(pk=room_id, classroom_id=user.classroom_id, members__user=user)
        .first()
    )


def _utc_ms(moment):
    """Envelope 시각 형식: UTC ISO 8601 밀리초 Z."""
    return moment.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%S.") + (
        f"{moment.microsecond // 1000:03d}Z"
    )


def build_message_envelope(message, room, now):
    """chat.message.created Envelope. 본문 · 이름 같은 개인정보는 넣지 않는다."""
    return {
        "event_id": str(uuid.uuid4()),
        "event_type": MESSAGE_CREATED,
        "schema_version": SCHEMA_VERSION,
        "source": ENVELOPE_SOURCE,
        "occurred_at": _utc_ms(message.created_at),
        "produced_at": _utc_ms(now),
        "payload": {
            "message_id": str(message.pk),
            "room_id": str(room.pk),
            "class_id": str(room.classroom_id),
            "sender_id": str(message.sender_id),
            "room_type": room.room_type,
            "room_name": room.name,
        },
    }


def clean_content(content):
    """보낼 본문을 확인한다. 앞뒤 공백을 빼고 1~1000자가 아니면 400."""
    if not isinstance(content, str) or not content.strip():
        raise BusinessError("INVALID_MESSAGE", "메시지를 입력해 주세요.", 400)

    # 길이는 공백을 뺀 뒤에 센다 (저장도 뺀 값으로)
    content = content.strip()
    if len(content) > MESSAGE_MAX:
        raise BusinessError("INVALID_MESSAGE", f"메시지는 {MESSAGE_MAX}자까지 보낼 수 있어요.", 400)

    return content


@transaction.atomic
def send_message(user, room, content):
    """메시지를 저장하고 같은 트랜잭션에서 outbox에 Kafka 이벤트를 넣는다.

    - 닫힌 방은 읽기만 된다 (400 CHAT_ROOM_ARCHIVED).
    - 금칙어는 모든 반 단어와 방의 반 단어로 검사한다 (400 BANNED_WORD_INCLUDED).
    - 같은 방 메시지는 방 행을 잠그고 저장한다. id를 받은 순서대로 커밋돼서,
      id가 작은 메시지가 늦게 보여 안 읽은 수(마지막 읽은 id보다 큰 메시지)에서 빠지는 일이 없다.
    """
    content = clean_content(content)
    check_banned_words(content, classroom_id=room.classroom_id)

    # 잠금은 커밋까지 유지된다. 닫힘 여부도 잠근 행으로 다시 본다.
    # no_key: 방에 사람이 들어오는 것(참여자 insert의 외래 키 확인)까지 막지는 않는다
    locked = ChatRoom.objects.select_for_update(no_key=True).only("is_archived").get(pk=room.pk)
    if locked.is_archived:
        raise BusinessError("CHAT_ROOM_ARCHIVED", "닫힌 채팅방이라 메시지를 보낼 수 없어요.", 400)

    message = ChatMessage.objects.create(room=room, sender=user, content=content)

    # 목록 정렬용. save()가 아니라 update라 다른 필드를 덮어쓰지 않는다.
    # 동시에 보낸 메시지가 늦게 커밋돼도 시각이 뒤로 가지 않게, 더 최신일 때만 바꾼다
    ChatRoom.objects.filter(
        Q(last_message_at__isnull=True) | Q(last_message_at__lt=message.created_at), pk=room.pk
    ).update(last_message_at=message.created_at)

    # 메시지를 보냈으면 그 앞은 다 본 것이다 (내 메시지가 안 읽은 수에 남지 않게)
    move_last_read(user, room, message.pk)

    # 메시지와 같은 트랜잭션에 쓴다 → 메시지가 저장됐으면 이벤트도 반드시 남는다.
    # Kafka 발행은 outbox를 읽는 발행기가 따로 맡는다 (M3에서 진행)
    now = timezone.now()
    envelope = build_message_envelope(message, room, now)

    ChatOutbox.objects.create(
        event_id=envelope["event_id"],
        topic=CHAT_TOPIC,
        event_type=MESSAGE_CREATED,
        message_key=str(room.pk),
        envelope=envelope,
        next_attempt_at=now,  # 바로 발행 대상
    )

    return message


def move_last_read(user, room, message_id):
    """마지막으로 읽은 메시지를 message_id로 옮긴다. 앞으로만 움직인다.

    요청이 엇갈려 오래된 id가 늦게 와도 뒤로 돌아가지 않게, 조건부 update 한 번으로 처리한다.
    참여자가 아니면 바뀌는 행이 없다.
    """
    ChatRoomMember.objects.filter(room=room, user=user).filter(
        Q(last_read_message__isnull=True) | Q(last_read_message_id__lt=message_id)
    ).update(last_read_message_id=message_id)


@transaction.atomic
def mark_read(user, room, message_id):
    """방을 message_id까지 읽었다고 기록하고, 남은 안 읽은 수를 돌려준다.

    message_id는 이 방의 메시지여야 한다 (아니면 404 CHAT_MESSAGE_NOT_FOUND).
    """
    if not ChatMessage.objects.filter(pk=message_id, room=room).exists():
        raise BusinessError("CHAT_MESSAGE_NOT_FOUND", "이 채팅방의 메시지가 아니에요.", 404)

    move_last_read(user, room, message_id)
    return with_unread_count(ChatRoom.objects.filter(pk=room.pk), user).get().unread_count


def with_unread_count(rooms, user):
    """방마다 내가 안 읽은 메시지 수를 unread_count로 붙인다.

    세는 메시지: 마지막으로 읽은 메시지 뒤에 온 것 중
    - 다른 사람이 보낸 일반 메시지 (내 메시지 · system 안내는 빼고)
    - 숨기거나 지우지 않은 것 (본문이 안 보이는 메시지는 알릴 게 없다)
    - 내가 들어온 뒤에 온 것 (들어오기 전 대화가 전부 안 읽음으로 잡히지 않게)
    """
    membership = ChatRoomMember.objects.filter(room=OuterRef("pk"), user=user)
    rooms = rooms.annotate(
        my_last_read_id=Subquery(membership.values("last_read_message_id")[:1]),
        my_joined_at=Subquery(membership.values("created_at")[:1]),
    )

    unread = (
        ChatMessage.objects.filter(
            room=OuterRef("pk"),
            message_type=ChatMessage.MessageType.TEXT,
            is_hidden=False,
            deleted_at__isnull=True,
            created_at__gte=OuterRef("my_joined_at"),
            # 아직 아무것도 안 읽었으면 0 → 들어온 뒤 메시지 전부
            id__gt=Coalesce(OuterRef("my_last_read_id"), Value(0)),
        )
        .exclude(sender=user)
        .order_by()
        .values("room")
        .annotate(count=Count("id"))
        .values("count")
    )
    return rooms.annotate(
        unread_count=Coalesce(Subquery(unread, output_field=IntegerField()), Value(0))
    )
