"""채팅 REST URL. WebSocket 주소는 routing.py에 있다."""

from django.urls import path

from apps.chat import views

urlpatterns = [
    # GET 내 채팅방 목록
    path("chat-rooms/", views.ChatRoomListView.as_view(), name="chat-room-list"),
    # GET 이전 메시지 (커서)
    path(
        "chat-rooms/<int:pk>/messages/",
        views.ChatMessageListView.as_view(),
        name="chat-message-list",
    ),
    # PUT 읽음 처리
    path("chat-rooms/<int:pk>/read/", views.ChatRoomReadView.as_view(), name="chat-room-read"),
]
