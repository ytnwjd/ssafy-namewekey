"""채용 공고 API URL."""

from django.urls import path

from apps.jobs.views import (
    JobPostingDetailView,
    JobPostingListView,
    JobRecommendationListView,
)

urlpatterns = [
    path(
        "jobs/",
        JobPostingListView.as_view(),
        name="job-posting-list",
    ),
    path(
        "jobs/recommendations/",
        JobRecommendationListView.as_view(),
        name="job-recommendation-list",
    ),
    path(
        "jobs/<int:pk>/",
        JobPostingDetailView.as_view(),
        name="job-posting-detail",
    ),
]
