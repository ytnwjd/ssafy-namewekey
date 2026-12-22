from django.urls import path

from . import skill_comparison, views
from .github_activity import GithubActivity

urlpatterns = [
    path("github/", GithubActivity.as_view(), name="github-activity"),
    path("skills/comparison/", skill_comparison.skill_comparison, name="skill-comparison"),
    path("bluesky/status/", skill_comparison.bluesky_status, name="bluesky-status"),
    path("bluesky/rising/", views.bluesky_rising),
    path("bluesky/mentions/", views.bluesky_mentions),
]
