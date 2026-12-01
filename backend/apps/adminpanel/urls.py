"""관리자 URL."""

from django.urls import path

from apps.adminpanel import views

urlpatterns = [
    path(
        "admin/signup-requests/",
        views.SignupRequestListView.as_view(),
        name="admin-signup-request-list",
    ),
    path(
        "admin/signup-requests/<int:pk>/decision/",
        views.SignupDecisionView.as_view(),
        name="admin-signup-decision",
    ),
]
