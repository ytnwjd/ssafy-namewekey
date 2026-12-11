"""채용 공고 API URL."""

from django.urls import path

from apps.jobs.views import (
    JobPostingDetailView,
    JobPostingListView,
    JobRecommendationListView,
    JobScrapListView,
    JobScrapView,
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
        "jobs/scraps/",
        JobScrapListView.as_view(),
        name="job-scrap-list",
    ),
    path(
        "jobs/<int:pk>/",
        JobPostingDetailView.as_view(),
        name="job-posting-detail",
    ),
    path(
        "jobs/<int:pk>/scrap/",
        JobScrapView.as_view(),
        name="job-scrap-detail",
    ),
]
