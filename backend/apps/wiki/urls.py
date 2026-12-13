"""위키 API URL."""

from django.urls import path

from apps.wiki.views import (
    WikiDocumentDetailView,
    WikiMemberListView,
    WikiRevisionCompareView,
    WikiRevisionHideView,
    WikiRevisionListView,
    WikiSectionDetailView,
    WikiSectionListView,
    WikiSectionOrderView,
)

urlpatterns = [
    path("wiki-documents/", WikiMemberListView.as_view(), name="wiki-member-list"),
    path("wiki-documents/<int:pk>/", WikiDocumentDetailView.as_view(), name="wiki-document-detail"),
    path(
        "wiki-documents/<int:pk>/sections/",
        WikiSectionListView.as_view(),
        name="wiki-section-list",
    ),
    path(
        "wiki-documents/<int:pk>/sections/order/",
        WikiSectionOrderView.as_view(),
        name="wiki-section-order",
    ),
    path(
        "wiki-documents/<int:pk>/sections/<int:section_id>/",
        WikiSectionDetailView.as_view(),
        name="wiki-section-detail",
    ),
    path(
        "wiki-documents/<int:pk>/revisions/",
        WikiRevisionListView.as_view(),
        name="wiki-revision-list",
    ),
    # compare가 revisions/<id>/ 꼴의 다른 경로보다 먼저 오게 둔다
    path(
        "wiki-documents/<int:pk>/revisions/compare/",
        WikiRevisionCompareView.as_view(),
        name="wiki-revision-compare",
    ),
    path(
        "wiki-documents/<int:pk>/revisions/<int:revision_id>/hide/",
        WikiRevisionHideView.as_view(),
        name="wiki-revision-hide",
    ),
]
