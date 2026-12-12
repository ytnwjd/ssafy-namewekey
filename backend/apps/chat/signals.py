"""권한이 바뀐 사용자의 열린 채팅 연결에 다시 확인하라고 알린다.

연결은 메시지를 보낼 때도 권한을 다시 보지만, 받기만 하는 연결은 보내지 않으니
여기서 알려야 바로 닫힌다. 연결이 없으면 알림은 아무 일도 하지 않는다.

모델 save · delete만 잡는다. queryset.update()로 바꾸면 시그널이 없어서 다음 전송 때 닫힌다.
"""

import logging

from asgiref.sync import async_to_sync
from channels.layers import get_channel_layer
from django.db import transaction
from django.db.models.signals import post_delete, post_save
from django.dispatch import receiver

from apps.accounts.models import User
from apps.chat.consumers import user_group
from apps.chat.models import ChatRoomMember

logger = logging.getLogger(__name__)

# 이 필드가 바뀔 때만 알린다. last_login처럼 권한과 상관없는 저장은 건너뛴다
PERMISSION_FIELDS = {"is_active", "status", "classroom"}


def notify_recheck(user_id):
    """커밋이 끝난 뒤 그 사용자의 연결에 권한을 다시 확인하라고 보낸다.

    커밋 전에 보내면 연결이 아직 바뀌기 전 값을 읽는다. 롤백되면 보내지 않는다.
    """

    def send():
        # 알림이 실패해도 저장은 이미 끝났다. 남은 연결은 다음 전송 때 닫힌다
        try:
            async_to_sync(get_channel_layer().group_send)(
                user_group(user_id), {"type": "chat.recheck"}
            )
        except Exception:
            logger.exception("채팅 권한 변경 알림 실패 user_id=%s", user_id)

    transaction.on_commit(send)


@receiver(post_save, sender=User)
def user_saved(sender, instance, created, update_fields=None, **kwargs):
    """비활성 · 가입 상태 · 반이 바뀌었을 수 있으면 알린다. 새 사용자는 연결이 없다."""
    if created:
        return
    if update_fields is not None and not PERMISSION_FIELDS & set(update_fields):
        return
    notify_recheck(instance.pk)


@receiver(post_delete, sender=User)
def user_deleted(sender, instance, **kwargs):
    """삭제된 사용자의 연결을 닫는다."""
    notify_recheck(instance.pk)


@receiver(post_delete, sender=ChatRoomMember)
def member_removed(sender, instance, **kwargs):
    """방에서 빠진 사용자의 연결을 닫는다. 같은 사용자의 다른 방 연결은 그대로 둔다."""
    notify_recheck(instance.user_id)
