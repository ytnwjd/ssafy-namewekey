"""기업 API URL."""

from django.urls import path

from apps.companies.views import CompanyListView

urlpatterns = [
    path("companies/", CompanyListView.as_view(), name="company-list"),
]
