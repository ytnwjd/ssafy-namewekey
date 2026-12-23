"""채팅 REST API. 메시지 송수신은 consumers.py의 WebSocket이 맡는다."""

from django.db.models import F
from drf_spectacular.utils import OpenApiParameter, PolymorphicProxySerializer, extend_schema
from rest_framework import generics
from rest_framework.exceptions import NotFound
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.chat.models import ChatMessage, ChatRoom
from apps.chat.reactions import set_reaction
from apps.chat.serializers import (
    ChatMessageSerializer,
    ChatReactionResponseSerializer,
    ChatReactionWriteSerializer,
    ChatReadResponseSerializer,
    ChatReadSerializer,
    ChatRoomBrowseSerializer,
    ChatRoomSerializer,
    group_reactions,
)
from apps.chat.services import (
    browse_rooms,
    join_room,
    mark_read,
    member_room,
    with_member_count,
    with_unread_count,
)
from apps.common.pagination import CursorPagination
from apps.common.permissions import MAX_BIGINT


class ChatRoomListView(APIView):
    """채팅방 목록. 우리 반 방만, 닫힌 방 제외. mine은 참여 중인 방, all은 참여하지 않은 방까지."""

    @extend_schema(
        parameters=[
            OpenApiParameter(
                "tab", str, enum=["mine", "all"], description="mine(기본): 내 채팅방, all: 전체"
            ),
        ],
        responses=PolymorphicProxySerializer(
            component_name="ChatRoomListItem",
            serializers=[ChatRoomSerializer, ChatRoomBrowseSerializer],
            resource_type_field_name=None,
            many=True,
        ),
    )
    def get(self, request):
        """mine은 최근 메시지가 있는 방부터 (메시지가 없는 방은 뒤에 id순).

        all은 참여하지 않은 방부터 이름순.
        """
        user = request.user

        if request.query_params.get("tab") == "all":
            rooms = browse_rooms(user).filter(is_archived=False).order_by("is_joined", "name")
            return Response(ChatRoomBrowseSerializer(rooms, many=True).data)

        # 루트처럼 반이 없는 사용자는 참여한 방이 없다
        if user.classroom_id is None:
            return Response([])

        # 최근 대화가 있는 방이 위로, 대화가 없는 방은 맨 뒤로
        rooms = list(
            with_member_count(
                with_unread_count(
                    ChatRoom.objects.filter(
                        classroom_id=user.classroom_id, is_archived=False, members__user=user
                    ),
                    user,
                )
            ).order_by(F("last_message_at").desc(nulls_last=True), "id")
        )

        # 방마다 가장 최근 메시지 하나 (PostgreSQL DISTINCT ON).
        # 방 수만큼 쿼리하지 않도록 한 번에 가져와 serializer에 넘긴다
        last_messages = {
            message.room_id: message
            for message in ChatMessage.objects.filter(room__in=rooms)
            .select_related("sender")
            .order_by("room_id", "-id")
            .distinct("room_id")
        }

        context = {"last_messages": last_messages}
        return Response(ChatRoomSerializer(rooms, many=True, context=context).data)


class ChatMessagePagination(CursorPagination):
    """이전 메시지. 최근순 30개씩."""

    page_size = 30


class ChatMessageListView(generics.ListAPIView):
    """이전 메시지 불러오기. 참여 중인 방만 (아니면 404)."""

    serializer_class = ChatMessageSerializer
    pagination_class = ChatMessagePagination

    def get_queryset(self):
        """방 권한을 먼저 확인한다."""
        if getattr(self, "swagger_fake_view", False):
            return ChatMessage.objects.none()

        # bigint보다 큰 id는 DB 에러가 나므로 조회 전에 걸러낸다
        pk = self.kwargs["pk"]
        room = member_room(self.request.user, pk) if pk <= MAX_BIGINT else None

        # 다른 반 방 · 참여 안 한 방도 403이 아니라 404 (방이 있는지도 알리지 않는다)
        if room is None:
            raise NotFound()

        return (
            ChatMessage.objects.filter(room=room)
            .select_related("sender")
            .prefetch_related("reactions")
        )


class ChatReactionView(APIView):
    """메시지에 이모티콘 달기 · 떼기. 바뀌면 방 전체에 chat.reaction으로 알린다."""

    @extend_schema(request=ChatReactionWriteSerializer, responses=ChatReactionResponseSerializer)
    def post(self, request, pk):
        """단다. 이미 달았으면 그대로 200, 한 메시지에 10개를 넘으면 400."""
        return self._respond(request.user, pk, request.data, added=True)

    @extend_schema(
        parameters=[ChatReactionWriteSerializer], responses=ChatReactionResponseSerializer
    )
    def delete(self, request, pk):
        """뗀다. 단 적이 없으면 그대로 200."""
        return self._respond(request.user, pk, request.query_params, added=False)

    def _respond(self, user, pk, data, added):
        """참여 중인 방의 메시지만 (아니면 404)."""
        serializer = ChatReactionWriteSerializer(data=data)
        serializer.is_valid(raise_exception=True)

        emoji = serializer.validated_data["emoji"]
        message = set_reaction(user, pk, emoji, added) if pk <= MAX_BIGINT else None
        if message is None:
            raise NotFound()

        return Response({"message_id": message.pk, "reactions": group_reactions(message)})


class ChatRoomJoinView(APIView):
    """채팅방 참여. 우리 반의 열린 방만."""

    @extend_schema(request=None, responses=ChatRoomBrowseSerializer)
    def post(self, request, pk):
        """다른 반 방 · 없는 방은 404, 닫힌 방은 409. 이미 참여 중이면 그대로 200."""
        room = join_room(request.user, pk) if pk <= MAX_BIGINT else None
        if room is None:
            raise NotFound()

        return Response(ChatRoomBrowseSerializer(browse_rooms(request.user).get(pk=room.pk)).data)


class ChatRoomReadView(APIView):
    """읽음 처리. 방에서 본 마지막 메시지까지 읽었다고 기록한다."""

    @extend_schema(request=ChatReadSerializer, responses=ChatReadResponseSerializer)
    def put(self, request, pk):
        """참여 중인 방만 (아니면 404). 읽은 위치는 앞으로만 움직인다."""
        room = member_room(request.user, pk) if pk <= MAX_BIGINT else None
        if room is None:
            raise NotFound()

        serializer = ChatReadSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        unread_count = mark_read(request.user, room, serializer.validated_data["message_id"])
        return Response({"unread_count": unread_count})
