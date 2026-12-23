"""채팅방 · 참여자 · 메시지 · 이모티콘 반응 · Kafka 발행 대기열.

채팅방은 반마다 따로 있고, 메시지는 방 참여자만 읽고 쓴다.
메시지를 저장할 때 같은 트랜잭션에서 outbox에 Kafka 이벤트를 넣는다 (Transactional Outbox).
"""

import uuid

from django.conf import settings
from django.db import models

from apps.common.models import TimeStampedModel


class ChatRoom(TimeStampedModel):
    """채팅방. 반 전체방 · 기업방 · 주제방."""

    class RoomType(models.TextChoices):
        """방 종류. Kafka chat.events의 room_type도 같은 값을 쓴다."""

        ALL = "all", "반 전체방"
        COMPANY = "company", "기업방"
        TOPIC = "topic", "주제방"

    classroom = models.ForeignKey(
        "accounts.Classroom",
        verbose_name="반",
        on_delete=models.RESTRICT,
        db_column="class_id",
        db_index=False,  # uq_chat_room_class_name이 대신한다
        related_name="chat_rooms",
    )
    room_type = models.CharField("방 종류", max_length=20, choices=RoomType.choices)
    name = models.CharField("방 이름", max_length=50)
    description = models.CharField("설명", max_length=200, default="", blank=True)
    company = models.ForeignKey(
        "companies.Company",
        verbose_name="기업",
        on_delete=models.RESTRICT,
        null=True,
        blank=True,
        related_name="chat_rooms",
    )
    is_default = models.BooleanField("가입 승인 때 자동 참여", default=False)
    is_archived = models.BooleanField("닫힘", default=False)
    hot_until = models.DateTimeField("HOT 표시 종료 시각", null=True, blank=True)
    last_message_at = models.DateTimeField("마지막 메시지 시각", null=True, blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="만든 사람",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="+",
    )

    class Meta:
        db_table = "chat_room"
        verbose_name = verbose_name_plural = "채팅방"
        constraints = [
            models.UniqueConstraint(fields=["classroom", "name"], name="uq_chat_room_class_name"),
            # company가 null인 방(전체 · 주제방)끼리는 막지 않는다 (null끼리는 다르게 본다)
            models.UniqueConstraint(
                fields=["classroom", "company"], name="uq_chat_room_class_company"
            ),
        ]

    def __str__(self):
        """admin 등에서 방 이름으로 보여 준다."""
        return self.name


class ChatRoomMember(models.Model):
    """채팅방 참여자. 메시지 권한 검사와 내 채팅방 목록의 기준."""

    room = models.ForeignKey(
        ChatRoom,
        verbose_name="채팅방",
        on_delete=models.CASCADE,
        db_index=False,  # uq_chat_room_member_room_user가 대신한다
        related_name="members",
    )
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="사용자",
        on_delete=models.CASCADE,
        related_name="chat_memberships",
    )
    last_read_message = models.ForeignKey(
        "ChatMessage",
        verbose_name="마지막으로 읽은 메시지",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="+",
    )
    created_at = models.DateTimeField("참여 시각", auto_now_add=True)

    class Meta:
        db_table = "chat_room_member"
        verbose_name = verbose_name_plural = "채팅방 참여자"
        constraints = [
            models.UniqueConstraint(fields=["room", "user"], name="uq_chat_room_member_room_user")
        ]


class ChatMessage(models.Model):
    """채팅 메시지. 고치기 기능이 없어 updated_at이 없다."""

    class MessageType(models.TextChoices):
        """메시지 종류."""

        TEXT = "text", "일반"
        SYSTEM = "system", "시스템"

    room = models.ForeignKey(
        ChatRoom,
        verbose_name="채팅방",
        on_delete=models.CASCADE,
        db_index=False,  # ix_chat_message_room_created가 대신한다
        related_name="messages",
    )
    sender = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="보낸 사람",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="chat_messages",
    )
    message_type = models.CharField(
        "메시지 종류", max_length=20, choices=MessageType.choices, default=MessageType.TEXT
    )
    content = models.TextField("본문")
    is_hidden = models.BooleanField("숨김", default=False)
    deleted_at = models.DateTimeField("삭제 시각", null=True, blank=True)
    created_at = models.DateTimeField("보낸 시각", auto_now_add=True)

    class Meta:
        db_table = "chat_message"
        verbose_name = verbose_name_plural = "채팅 메시지"
        indexes = [
            models.Index(fields=["room", "created_at"], name="ix_chat_message_room_created"),
        ]


class ChatMessageReaction(models.Model):
    """메시지에 단 이모티콘 하나. 한 사람이 한 메시지에 같은 이모티콘은 한 번만 단다."""

    message = models.ForeignKey(
        ChatMessage,
        verbose_name="메시지",
        on_delete=models.CASCADE,
        db_index=False,  # uq_chat_reaction_message_user_emoji가 대신한다
        related_name="reactions",
    )
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="단 사람",
        on_delete=models.CASCADE,
        related_name="chat_reactions",
    )
    emoji = models.CharField("이모티콘", max_length=16)
    created_at = models.DateTimeField("단 시각", auto_now_add=True)

    class Meta:
        db_table = "chat_message_reaction"
        verbose_name = verbose_name_plural = "채팅 이모티콘 반응"
        constraints = [
            models.UniqueConstraint(
                fields=["message", "user", "emoji"], name="uq_chat_reaction_message_user_emoji"
            )
        ]


class ChatOutbox(TimeStampedModel):
    """Kafka 발행 대기열. 메시지와 같은 트랜잭션에서 넣고 발행기(M3)가 꺼내 보낸다.

    Envelope 안에 필요한 값을 다 담으므로 chat_message와 FK로 잇지 않는다.
    """

    class Status(models.TextChoices):
        """발행 상태."""

        PENDING = "pending", "보낼 것"
        SENT = "sent", "보냄"
        FAILED = "failed", "실패"

    event_id = models.UUIDField("이벤트 id", unique=True, default=uuid.uuid4)
    topic = models.CharField("토픽", max_length=100)
    event_type = models.CharField("이벤트 종류", max_length=100)
    message_key = models.CharField("Kafka key", max_length=128)
    envelope = models.JSONField("Envelope")
    status = models.CharField("상태", max_length=20, choices=Status.choices, default=Status.PENDING)
    attempt_count = models.SmallIntegerField("보낸 횟수", default=0)
    next_attempt_at = models.DateTimeField("다음에 보낼 수 있는 시각")
    locked_until = models.DateTimeField("잡아 둔 시각", null=True, blank=True)
    lock_token = models.UUIDField("잡은 발행기", null=True, blank=True)
    last_error = models.CharField("마지막 실패 이유", max_length=500, default="", blank=True)
    sent_at = models.DateTimeField("보낸 시각", null=True, blank=True)

    class Meta:
        db_table = "chat_outbox"
        verbose_name = verbose_name_plural = "채팅 이벤트 발행 대기열"
        indexes = [
            models.Index(fields=["status", "next_attempt_at"], name="ix_chat_outbox_status_next"),
            models.Index(fields=["sent_at"], name="ix_chat_outbox_sent"),
        ]
