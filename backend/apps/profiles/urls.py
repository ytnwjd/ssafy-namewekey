"""프로필 API URL."""

from django.urls import path

from apps.profiles.views import JobRoleListView

urlpatterns = [
    path("job-roles/", JobRoleListView.as_view(), name="job-role-list"),
]
