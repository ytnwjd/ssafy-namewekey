"""채팅 WebSocket. ws/chat/{room_id}/?token=<access 토큰>

받는 이벤트: chat.send {content, client_id}
보내는 이벤트: chat.ready {} (연결을 받아 줬을 때 한 번, 나만)
            chat.message {message, client_id} (방 전체)
            chat.reaction {message_id, emoji, user_id, added} (방 전체, 이모티콘을 달거나 뗐을 때)
            chat.error {code, message, details, client_id} (보낸 사람만)

권한은 연결할 때와 메시지를 보낼 때마다 확인한다. 연결 중에 비활성 · 승인 취소 ·
방에서 빠짐이 생기면 signals.py가 사용자 그룹으로 다시 확인하라고 알려서, 받기만 하는
연결도 바로 닫는다.
"""

import json
from urllib.parse import parse_qs

from asgiref.sync import async_to_sync
from channels.generic.websocket import JsonWebsocketConsumer
from rest_framework_simplejwt.exceptions import TokenError
from rest_framework_simplejwt.tokens import AccessToken

from apps.accounts.models import User
from apps.chat.rate_limit import check_send_rate
from apps.chat.serializers import ChatMessageSerializer
from apps.chat.services import is_storable, member_room, send_message
from apps.common.exceptions import BusinessError
from apps.common.permissions import MAX_BIGINT

# 연결을 닫는 이유
CLOSE_UNAUTHORIZED = 4401  # 토큰 없음 · 만료 · 잘못됨 → 화면이 토큰을 새로 받아 다시 연결
CLOSE_FORBIDDEN = 4403  # 승인 전 · 참여자 아님 · 없는 방 → 다시 연결하지 않음

# client_id는 화면이 만든 값이라 길이만 제한해서 돌려준다
CLIENT_ID_MAX = 64


def room_group(room_id):
    """같은 방 연결을 묶는 channel layer 그룹 이름."""
    return f"chat_room_{room_id}"


def user_group(user_id):
    """한 사용자의 모든 채팅 연결을 묶는 그룹 이름. 권한이 바뀌면 여기로 알린다."""
    return f"chat_user_{user_id}"


def user_from_token(token):
    """access 토큰의 사용자. 토큰이 잘못됐거나 탈퇴 · 비활성이면 None."""
    try:
        user_id = AccessToken(token)["user_id"]
    except (TokenError, KeyError):
        return None
    return User.objects.filter(pk=user_id, is_active=True).first()


def close_code_for(user, room_id):
    """지금 이 방에서 말할 수 있으면 (None, 방), 아니면 (닫는 코드, None).

    연결할 때와 보낼 때 같은 기준으로 판단한다.
    """
    if user is None:
        return CLOSE_UNAUTHORIZED, None

    # 승인 전이면 방을 찾지도 않는다. bigint보다 큰 id는 DB 에러가 나므로 거른다
    room = None
    if user.status == User.Status.APPROVED and room_id <= MAX_BIGINT:
        room = member_room(user, room_id)

    if room is None:
        return CLOSE_FORBIDDEN, None
    return None, room


class ChatConsumer(JsonWebsocketConsumer):
    """채팅방 하나에 대한 연결."""

    room = None
    group = None
    user_group = None

    def connect(self):
        """토큰 · 승인 · 방 참여를 확인하고 방 그룹에 들어간다.

        닫는 이유를 코드로 알리려면 먼저 accept해야 해서, 거절할 때도 accept 후 close한다.
        """
        self.accept()

        # 브라우저 WebSocket은 헤더를 못 붙여서 토큰을 query string으로 받는다
        query = parse_qs(self.scope["query_string"].decode(errors="replace"))
        user = user_from_token(query.get("token", [""])[0])

        code, room = close_code_for(user, self.scope["url_route"]["kwargs"]["room_id"])
        if code:
            self.close(code=code)
            return

        self.user = user
        self.room = room
        self.group = room_group(room.pk)
        self.user_group = user_group(user.pk)
        async_to_sync(self.channel_layer.group_add)(self.group, self.channel_name)
        async_to_sync(self.channel_layer.group_add)(self.user_group, self.channel_name)
        # 거절할 때도 accept 후 close해서, 화면은 onopen만으로 연결 성공을 알 수 없다.
        # 권한 확인 · 그룹 참여까지 끝났다고 알려 준다 (화면은 이때 재시도 횟수를 되돌린다)
        self.send_json({"type": "chat.ready"})

    def disconnect(self, code):
        """방 · 사용자 그룹에서 빠진다. 거절당한 연결은 그룹에 없다."""
        self.discard_groups()

    def discard_groups(self):
        """들어가 있는 그룹에서 모두 빠진다."""
        for group in (self.group, self.user_group):
            if group:
                async_to_sync(self.channel_layer.group_discard)(group, self.channel_name)
        self.group = None
        self.user_group = None

    def receive(self, text_data=None, bytes_data=None, **kwargs):
        """JSON으로 읽을 수 없는 요청(깨진 JSON · 너무 깊은 JSON · 바이너리)은 None으로 넘긴다.

        그대로 두면 예외가 consumer 밖으로 나가 서버 에러로 남고 연결이 끊긴다.
        """
        try:
            content = json.loads(text_data or "")
        except (ValueError, RecursionError):
            content = None
        self.receive_json(content, **kwargs)

    def receive_json(self, content, **kwargs):
        """chat.send만 받는다."""
        # 거절해서 닫는 중인 연결로 온 메시지는 무시한다
        if self.room is None:
            return

        # client_id는 화면이 보낸 메시지와 응답을 짝짓는 값. 문자열만 받고 길이를 자른다
        client_id = content.get("client_id") if isinstance(content, dict) else None
        if not isinstance(client_id, str) or not is_storable(client_id):
            client_id = None
        client_id = client_id[:CLIENT_ID_MAX] if client_id else None

        # 잘못된 요청도 함께 센다. DB를 보기 전에 막아서 도배해도 부담이 적다
        try:
            check_send_rate(self.user.pk)
        except BusinessError as error:
            self.send_error(error, client_id)
            return

        # 1차는 보내기만 있다. 그 밖의 요청은 에러로 돌려준다
        if not isinstance(content, dict) or content.get("type") != "chat.send":
            self.send_error(
                BusinessError("INVALID_MESSAGE", "알 수 없는 요청이에요.", 400), client_id
            )
            return

        # 연결한 뒤 바뀌었을 수 있으니 사용자 · 방을 새로 읽는다 (비활성 · 승인 취소 · 방에서 빠짐)
        if not self.recheck():
            return

        # 저장 · 금칙어 검사는 REST와 같은 서비스 함수를 쓴다. 닫힌 방은 여기서 400으로 거른다
        try:
            message = send_message(self.user, self.room, content.get("content"))
        except BusinessError as error:
            self.send_error(error, client_id)
            return

        # 저장이 끝난 뒤 방 전체(나 포함)에 보낸다. 내 화면은 client_id로 보내는 중 표시를 지운다
        async_to_sync(self.channel_layer.group_send)(
            self.group,
            {
                "type": "chat.broadcast",
                "message": ChatMessageSerializer(message).data,
                "client_id": client_id,
            },
        )

    def recheck(self):
        """사용자 · 방을 새로 읽어 권한을 확인한다. 권한이 없으면 연결을 닫고 False."""
        user = User.objects.filter(pk=self.user.pk, is_active=True).first()
        code, room = close_code_for(user, self.room.pk)
        if code:
            self.leave(code)
            return False
        self.user, self.room = user, room
        return True

    def leave(self, code):
        """권한이 사라진 연결을 그룹에서 빼고 닫는다. 이후 방 메시지도 받지 않는다."""
        self.discard_groups()
        self.room = None
        self.close(code=code)

    def chat_recheck(self, event):
        """사용자 그룹에 온 권한 변경 알림. 받기만 하는 연결도 여기서 닫힌다."""
        # 이미 닫는 중이면 할 일이 없다
        if self.room is None:
            return
        self.recheck()

    def chat_broadcast(self, event):
        """방 그룹에 온 새 메시지를 이 연결로 보낸다."""
        self.send_json(
            {"type": "chat.message", "message": event["message"], "client_id": event["client_id"]}
        )

    def chat_reaction(self, event):
        """방 그룹에 온 이모티콘 변경을 이 연결로 보낸다. 달기 · 떼기는 REST로 한다."""
        self.send_json(
            {
                "type": "chat.reaction",
                "message_id": event["message_id"],
                "emoji": event["emoji"],
                "user_id": event["user_id"],
                "added": event["added"],
            }
        )

    def send_error(self, error, client_id):
        """보낸 사람에게만 실패를 알린다. 모양은 REST 에러와 같다."""
        self.send_json(
            {
                "type": "chat.error",
                "code": error.code,
                "message": error.message,
                "details": error.details,
                "client_id": client_id,
            }
        )
