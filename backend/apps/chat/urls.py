"""채팅 REST URL. WebSocket 주소는 routing.py에 있다."""

from django.urls import path

from apps.chat import views

urlpatterns = [
    # GET 채팅방 목록 (?tab=mine 내 채팅방 | all 전체)
    path("chat-rooms/", views.ChatRoomListView.as_view(), name="chat-room-list"),
    # GET 이전 메시지 (커서)
    path(
        "chat-rooms/<int:pk>/messages/",
        views.ChatMessageListView.as_view(),
        name="chat-message-list",
    ),
    # POST 참여
    path("chat-rooms/<int:pk>/members/", views.ChatRoomJoinView.as_view(), name="chat-room-join"),
    # POST 이모티콘 달기 · DELETE ?emoji= 떼기
    path(
        "chat-messages/<int:pk>/reactions/",
        views.ChatReactionView.as_view(),
        name="chat-message-reactions",
    ),
    # PUT 읽음 처리
    path("chat-rooms/<int:pk>/read/", views.ChatRoomReadView.as_view(), name="chat-room-read"),
]
