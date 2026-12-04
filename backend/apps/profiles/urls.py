"""프로필 API URL."""

from django.urls import path

from apps.profiles.views import JobRoleListView, SkillSearchView

urlpatterns = [
    path("job-roles/", JobRoleListView.as_view(), name="job-role-list"),
    path("skills/", SkillSearchView.as_view(), name="skill-search"),
]
