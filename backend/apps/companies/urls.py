"""기업 API URL."""

from django.urls import path

from apps.companies.views import CompanyDetailView, CompanyListCreateView, CompanyNewsView

urlpatterns = [
    path("companies/", CompanyListCreateView.as_view(), name="company-list"),
    path("companies/<int:pk>/", CompanyDetailView.as_view(), name="company-detail"),
    path("companies/<int:pk>/news/", CompanyNewsView.as_view(), name="company-news"),
]
