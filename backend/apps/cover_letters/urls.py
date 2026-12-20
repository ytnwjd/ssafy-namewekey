"""AI 자소서 API URL."""

from django.urls import path

from apps.cover_letters.views import DraftDetailView, DraftListView, MaterialsView

urlpatterns = [
    path("cover-letters/materials/", MaterialsView.as_view(), name="cover-letter-materials"),
    path("cover-letters/drafts/", DraftListView.as_view(), name="cover-letter-drafts"),
    path(
        "cover-letters/drafts/<int:pk>/",
        DraftDetailView.as_view(),
        name="cover-letter-draft-detail",
    ),
]
