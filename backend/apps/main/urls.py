"""메인 화면 API URL."""

from django.urls import path

from apps.main.views import CommunityView, NoticeListView

urlpatterns = [
    path("notices/", NoticeListView.as_view(), name="notice-list"),
    path("main/community/", CommunityView.as_view(), name="main-community"),
]
