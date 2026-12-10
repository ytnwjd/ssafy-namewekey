"""위키 API URL."""

from django.urls import path

from apps.wiki.views import WikiDocumentDetailView, WikiMemberListView, WikiSectionDetailView

urlpatterns = [
    path("wiki-documents/", WikiMemberListView.as_view(), name="wiki-member-list"),
    path("wiki-documents/<int:pk>/", WikiDocumentDetailView.as_view(), name="wiki-document-detail"),
    path(
        "wiki-documents/<int:pk>/sections/<int:section_id>/",
        WikiSectionDetailView.as_view(),
        name="wiki-section-detail",
    ),
]
