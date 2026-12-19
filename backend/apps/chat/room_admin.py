"""관리자 채팅방 관리: 만들기 · 고치기 · 닫기. 반장은 자기 반, 루트는 모든 반 (권한은 view에서)."""

from django.db import IntegrityError, transaction

from apps.accounts.models import User
from apps.chat.models import ChatRoom, ChatRoomMember
from apps.chat.services import default_room_name, lock_classroom
from apps.common.banned_words import check_banned_words
from apps.common.exceptions import BusinessError

ROOM_DUPLICATED = "CHAT_ROOM_DUPLICATED"


def _check_room_unique(classroom, name, company, exclude_id=None, room_type=None):
    """같은 반에 같은 이름 · 같은 기업방이 있으면 409. 반 행을 잠근 뒤에 부른다.

    반 전체방 기본 이름("○○반 전체")은 반 전체방만 쓴다. 다른 방이 먼저 쓰면 가입 승인 때
    반 전체방을 만들면서 이름이 겹친다.
    """
    if room_type != ChatRoom.RoomType.ALL and name == default_room_name(classroom):
        raise BusinessError(ROOM_DUPLICATED, "반 전체방 이름은 다른 방에 쓸 수 없어요.", 409)

    rooms = ChatRoom.objects.filter(classroom=classroom)
    if exclude_id is not None:
        rooms = rooms.exclude(pk=exclude_id)
    if rooms.filter(name=name).exists():
        raise BusinessError(ROOM_DUPLICATED, "같은 이름의 채팅방이 이미 있어요.", 409)
    if company is not None and rooms.filter(company=company).exists():
        raise BusinessError(ROOM_DUPLICATED, "이 기업의 채팅방이 이미 있어요.", 409)


def join_class_members(room):
    """반의 승인된 활성 사용자를 모두 방에 넣는다. 이미 있는 사람은 그대로 둔다."""
    users = User.objects.filter(
        classroom_id=room.classroom_id, status=User.Status.APPROVED, is_active=True
    ).values_list("pk", flat=True)
    ChatRoomMember.objects.bulk_create(
        [ChatRoomMember(room=room, user_id=user_id) for user_id in users],
        ignore_conflicts=True,
    )


@transaction.atomic
def create_room(user, classroom, data):
    """채팅방을 만든다.

    - 반 전체방(all)은 반마다 하나이고 항상 기본 방이다.
    - 같은 반에 같은 이름 · 같은 기업방이 있으면 409 CHAT_ROOM_DUPLICATED.
    - 기본 방(is_default)이면 지금 반 사용자를 모두 넣는다 (이후 승인되는 사람은 승인 때 들어온다).
    - 이름 · 설명은 반 사람 모두에게 보이므로 메시지처럼 금칙어를 검사한다 (400).
    """
    check_banned_words(data["name"], data.get("description", ""), classroom_id=classroom.pk)
    lock_classroom(classroom)

    room_type = data["room_type"]
    if room_type == ChatRoom.RoomType.ALL:
        if ChatRoom.objects.filter(classroom=classroom, room_type=room_type).exists():
            raise BusinessError(ROOM_DUPLICATED, "반 전체방은 반마다 하나만 만들 수 있어요.", 409)
        data["is_default"] = True

    _check_room_unique(classroom, data["name"], data.get("company"), room_type=room_type)

    # 반 행을 잠가서 위 검사로 충분하지만, unique 제약에 걸리면 같은 409로 돌려준다
    try:
        with transaction.atomic():
            room = ChatRoom.objects.create(classroom=classroom, created_by=user, **data)
    except IntegrityError:
        raise BusinessError(ROOM_DUPLICATED, "같은 채팅방이 이미 있어요.", 409) from None

    if room.is_default:
        join_class_members(room)
    return room


@transaction.atomic
def update_room(room, data):
    """이름 · 설명 · 닫기를 바꾼다. 보낸 필드만 저장한다.

    - 메시지를 보내면 last_message_at이 따로 바뀌므로, 행 전체가 아니라 바꾼 필드만 저장한다.
    - 닫힌 기본 방을 다시 열면 그사이 승인된 사람도 들어오게 반 사용자를 다시 넣는다.
    - 바꾼 이름 · 설명은 금칙어를 검사한다 (400).
    """
    check_banned_words(
        data.get("name", ""), data.get("description", ""), classroom_id=room.classroom_id
    )
    lock_classroom(room.classroom)
    # no_key: 참여자 추가의 외래키 확인(KEY SHARE)은 막지 않는다
    room = ChatRoom.objects.select_for_update(no_key=True).get(pk=room.pk)

    if "name" in data and data["name"] != room.name:
        _check_room_unique(
            room.classroom, data["name"], None, exclude_id=room.pk, room_type=room.room_type
        )

    reopened = room.is_archived and data.get("is_archived") is False
    changed = [field for field, value in data.items() if getattr(room, field) != value]
    for field in changed:
        setattr(room, field, data[field])

    if changed:
        try:
            with transaction.atomic():
                room.save(update_fields=[*changed, "updated_at"])
        except IntegrityError:
            raise BusinessError(ROOM_DUPLICATED, "같은 이름의 채팅방이 이미 있어요.", 409) from None

    if reopened and room.is_default:
        join_class_members(room)
    return room
