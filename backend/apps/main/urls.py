"""메인 화면 API URL."""

from django.urls import path

from apps.main.views import NoticeListView

urlpatterns = [
    path("notices/", NoticeListView.as_view(), name="notice-list"),
]
