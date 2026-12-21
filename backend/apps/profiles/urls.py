"""프로필 API URL."""

from django.urls import path

from apps.profiles.recommendations import MyRoleRecommendations
from apps.profiles.views import (
    JobRoleListView,
    MyInterestCompaniesView,
    MyProfileImageView,
    MyProfileView,
    MySkillDetailView,
    MySkillListView,
    ProfileImageView,
    SkillSearchView,
)

urlpatterns = [
    path(
        "users/me/recommended-roles/", MyRoleRecommendations.as_view(), name="my-recommended-roles"
    ),
    path("job-roles/", JobRoleListView.as_view(), name="job-role-list"),
    path("skills/", SkillSearchView.as_view(), name="skill-search"),
    path("users/me/profile/", MyProfileView.as_view(), name="my-profile"),
    path("users/me/skills/", MySkillListView.as_view(), name="my-skill-list"),
    path("users/me/skills/<str:slug>/", MySkillDetailView.as_view(), name="my-skill-detail"),
    path(
        "users/me/interest-companies/",
        MyInterestCompaniesView.as_view(),
        name="my-interest-companies",
    ),
    path("users/me/profile-image/", MyProfileImageView.as_view(), name="my-profile-image"),
    path("profile-images/<str:name>", ProfileImageView.as_view(), name="profile-image"),
]
