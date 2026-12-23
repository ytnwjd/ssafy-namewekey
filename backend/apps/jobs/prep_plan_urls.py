"""AI 준비 플랜 API URL."""

from django.urls import path

from apps.jobs.prep_plan_views import PrepPlanUsageView, PrepPlanView, PrepPlanWikiView

urlpatterns = [
    path("jobs/prep-plan/usage/", PrepPlanUsageView.as_view(), name="job-prep-plan-usage"),
    path("jobs/<int:pk>/prep-plan/", PrepPlanView.as_view(), name="job-prep-plan"),
    path("jobs/<int:pk>/prep-plan/wiki/", PrepPlanWikiView.as_view(), name="job-prep-plan-wiki"),
]
