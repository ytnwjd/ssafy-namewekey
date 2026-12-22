from django.urls import path

from . import skill_comparison, views

urlpatterns = [
    path("skills/comparison/", skill_comparison.skill_comparison, name="skill-comparison"),
    path("bluesky/status/", skill_comparison.bluesky_status, name="bluesky-status"),
    path("bluesky/rising/", views.bluesky_rising),
    path("bluesky/mentions/", views.bluesky_mentions),
]
