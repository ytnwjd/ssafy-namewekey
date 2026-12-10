"""프로필 API URL."""

from django.urls import path

from apps.profiles.views import JobRoleListView, MyProfileView, SkillSearchView

urlpatterns = [
    path("job-roles/", JobRoleListView.as_view(), name="job-role-list"),
    path("skills/", SkillSearchView.as_view(), name="skill-search"),
    path("users/me/profile/", MyProfileView.as_view(), name="my-profile"),
]
