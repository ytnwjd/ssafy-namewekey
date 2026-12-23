"""채팅 serializer. WebSocket chat.message의 message도 ChatMessageSerializer 모양이다."""

import emoji as emoji_data
from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers

from apps.accounts.masking import MaskedUserMixin, is_masked, mask_name
from apps.accounts.models import User
from apps.chat.models import ChatMessage, ChatRoom
from apps.common.permissions import MAX_BIGINT
from apps.profiles.images import ProfileImageField


class ChatSenderSerializer(MaskedUserMixin, serializers.ModelSerializer):
    """보낸 사람. 탈퇴했거나 system 메시지면 null. 시연 마스킹이면 미동의 사용자를 가린다."""

    profile_image = ProfileImageField()

    class Meta:
        model = User
        fields = ["id", "name", "profile_image"]


def visible_content(message):
    """숨긴 · 삭제된 메시지는 본문을 보내지 않는다."""
    if message.is_hidden or message.deleted_at is not None:
        return None
    return message.content


class ChatReactionSerializer(serializers.Serializer):
    """이모티콘 하나와 단 사람들. 화면은 user_ids로 개수와 내가 달았는지를 안다."""

    emoji = serializers.CharField()
    user_ids = serializers.ListField(child=serializers.IntegerField())


def group_reactions(message):
    """메시지의 반응을 이모티콘별로 묶는다. 먼저 달린 이모티콘부터."""
    # 숨긴 · 삭제된 메시지는 본문처럼 반응도 보내지 않는다
    if message.is_hidden or message.deleted_at is not None:
        return []

    grouped = {}
    for reaction in sorted(message.reactions.all(), key=lambda reaction: reaction.pk):
        grouped.setdefault(reaction.emoji, []).append(reaction.user_id)
    return [{"emoji": emoji, "user_ids": user_ids} for emoji, user_ids in grouped.items()]


class ChatMessageSerializer(serializers.ModelSerializer):
    """메시지 한 개."""

    content = serializers.SerializerMethodField()
    is_deleted = serializers.SerializerMethodField()
    sender = ChatSenderSerializer(read_only=True, allow_null=True)
    reactions = serializers.SerializerMethodField()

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
            "reactions",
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

    @extend_schema_field(ChatReactionSerializer(many=True))
    def get_reactions(self, message):
        """이모티콘별로 단 사람들."""
        return group_reactions(message)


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
        if not message.sender_id:
            return None
        sender = message.sender
        return mask_name(sender.name) if is_masked(sender) else sender.name


class ChatRoomSerializer(serializers.ModelSerializer):
    """채팅방 목록의 한 줄. context["last_messages"]에 방 id → 마지막 메시지를 넣는다.

    unread_count · member_count는 services의 with_unread_count · with_member_count로 붙인 값이다.
    """

    last_message = serializers.SerializerMethodField()
    member_count = serializers.IntegerField(read_only=True)
    unread_count = serializers.IntegerField(read_only=True)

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
            "member_count",
            "unread_count",
        ]

    @extend_schema_field(ChatLastMessageSerializer(allow_null=True))
    def get_last_message(self, room):
        """메시지가 없으면 null."""
        message = self.context["last_messages"].get(room.pk)
        return ChatLastMessageSerializer(message).data if message else None


class ChatRoomBrowseSerializer(serializers.ModelSerializer):
    """전체 채팅방의 한 줄. 참여하지 않은 방도 보이므로 대화 내용은 넣지 않는다.

    is_joined · member_count는 services.browse_rooms로 붙인 값이다.
    """

    is_joined = serializers.BooleanField(read_only=True)
    member_count = serializers.IntegerField(read_only=True)

    class Meta:
        model = ChatRoom
        fields = ["id", "name", "room_type", "description", "is_joined", "member_count"]


# 표준 표기(fully_qualified)와 피부색 같은 낱개 조각(component)만 받는다.
# "❤"처럼 덜 갖춰진 표기까지 받으면 같은 그림이 두 개로 갈라진다
REACTION_STATUSES = {
    emoji_data.STATUS["component"],
    emoji_data.STATUS["fully_qualified"],
}


class ChatReactionWriteSerializer(serializers.Serializer):
    """이모티콘 달기 · 떼기 요청. 유니코드 이모지 하나면 모두 된다."""

    emoji = serializers.CharField(max_length=16)

    def validate_emoji(self, value):
        """이모지 한 개인지. 글자나 이모지 여러 개는 받지 않는다."""
        if emoji_data.EMOJI_DATA.get(value, {}).get("status") not in REACTION_STATUSES:
            raise serializers.ValidationError("이모티콘 하나만 달 수 있어요.")
        return value


class ChatReactionResponseSerializer(serializers.Serializer):
    """달거나 뗀 뒤 이 메시지의 반응."""

    message_id = serializers.IntegerField()
    reactions = ChatReactionSerializer(many=True)


class ChatReadSerializer(serializers.Serializer):
    """읽음 처리 요청. 화면에서 본 마지막 메시지 id."""

    message_id = serializers.IntegerField(min_value=1, max_value=MAX_BIGINT)


class ChatReadResponseSerializer(serializers.Serializer):
    """읽음 처리 뒤 이 방의 안 읽은 수."""

    unread_count = serializers.IntegerField()
