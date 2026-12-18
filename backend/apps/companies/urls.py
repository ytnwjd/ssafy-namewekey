"""기업 API URL."""

from django.urls import path

from apps.companies.views import CompanyListCreateView

urlpatterns = [
    path("companies/", CompanyListCreateView.as_view(), name="company-list"),
]
