"""채팅 serializer. WebSocket chat.message의 message도 ChatMessageSerializer 모양이다."""

from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers

from apps.accounts.models import User
from apps.chat.models import ChatMessage, ChatRoom
from apps.profiles.images import ProfileImageField


class ChatSenderSerializer(serializers.ModelSerializer):
    """보낸 사람. 탈퇴했거나 system 메시지면 null."""

    profile_image = ProfileImageField()

    class Meta:
        model = User
        fields = ["id", "name", "profile_image"]


def visible_content(message):
    """숨긴 · 삭제된 메시지는 본문을 보내지 않는다."""
    if message.is_hidden or message.deleted_at is not None:
        return None
    return message.content


class ChatMessageSerializer(serializers.ModelSerializer):
    """메시지 한 개."""

    content = serializers.SerializerMethodField()
    is_deleted = serializers.SerializerMethodField()
    sender = ChatSenderSerializer(read_only=True, allow_null=True)

    class Meta:
        model = ChatMessage
        fields = [
            "id",
            "room_id",
            "message_type",
            "content",
            "is_hidden",
            "is_deleted",
            "sender",
            "created_at",
        ]

    @extend_schema_field(serializers.CharField(allow_null=True))
    def get_content(self, message):
        """숨긴 · 삭제된 메시지는 null."""
        return visible_content(message)

    @extend_schema_field(serializers.BooleanField())
    def get_is_deleted(self, message):
        """보낸 사람이 지운 메시지인지."""
        return message.deleted_at is not None


class ChatLastMessageSerializer(serializers.ModelSerializer):
    """채팅방 목록에 보이는 마지막 메시지."""

    content = serializers.SerializerMethodField()
    sender_name = serializers.SerializerMethodField()

    class Meta:
        model = ChatMessage
        fields = ["id", "content", "sender_name", "created_at"]

    @extend_schema_field(serializers.CharField(allow_null=True))
    def get_content(self, message):
        """숨긴 · 삭제된 메시지는 null."""
        return visible_content(message)

    @extend_schema_field(serializers.CharField(allow_null=True))
    def get_sender_name(self, message):
        """보낸 사람 이름. 탈퇴했거나 system 메시지면 null."""
        return message.sender.name if message.sender_id else None


class ChatRoomSerializer(serializers.ModelSerializer):
    """채팅방 목록의 한 줄. context["last_messages"]에 방 id → 마지막 메시지를 넣는다."""

    last_message = serializers.SerializerMethodField()

    class Meta:
        model = ChatRoom
        fields = [
            "id",
            "name",
            "room_type",
            "description",
            "is_default",
            "last_message_at",
            "last_message",
        ]

    @extend_schema_field(ChatLastMessageSerializer(allow_null=True))
    def get_last_message(self, room):
        """메시지가 없으면 null."""
        message = self.context["last_messages"].get(room.pk)
        return ChatLastMessageSerializer(message).data if message else None
