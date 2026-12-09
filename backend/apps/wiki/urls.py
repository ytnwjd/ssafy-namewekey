"""위키 API URL."""

from django.urls import path

from apps.wiki.views import WikiDocumentDetailView

urlpatterns = [
    path("wiki-documents/<int:pk>/", WikiDocumentDetailView.as_view(), name="wiki-document-detail"),
]
