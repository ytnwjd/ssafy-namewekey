"""메인 화면 API URL."""

from django.urls import path

from apps.main.github_activity import GithubActivity
from apps.main.views import CommunityView, NoticeListView

urlpatterns = [
    path("trends/github/", GithubActivity.as_view(), name="github-activity"),
    path("notices/", NoticeListView.as_view(), name="notice-list"),
    path("main/community/", CommunityView.as_view(), name="main-community"),
]
