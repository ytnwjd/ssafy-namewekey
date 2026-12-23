from django.urls import path

from . import role_skill_demand, skill_comparison, views, weekly_skill_demand
from .github_activity import GithubActivity

urlpatterns = [
    path(
        "jobs/weekly-skills/",
        weekly_skill_demand.weekly_skill_demand,
        name="weekly-skill-demand",
    ),
    path("jobs/role-skills/", role_skill_demand.role_skill_demand, name="role-skill-demand"),
    path("github/", GithubActivity.as_view(), name="github-activity"),
    path("skills/comparison/", skill_comparison.skill_comparison, name="skill-comparison"),
    path("bluesky/status/", skill_comparison.bluesky_status, name="bluesky-status"),
    path("bluesky/rising/", views.bluesky_rising),
    path("bluesky/mentions/", views.bluesky_mentions),
]
