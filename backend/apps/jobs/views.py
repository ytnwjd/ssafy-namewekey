"""채용 공고 조회 및 개인 맞춤 추천 API."""

from django.db.models import Prefetch
from drf_spectacular.utils import extend_schema
from rest_framework import generics

from apps.jobs.models import JobPosting, JobPostingSkill
from apps.jobs.selectors import (
    filter_job_postings,
    get_job_postings,
    order_job_postings,
)
from apps.jobs.serializers import (
    JobPostingDetailSerializer,
    JobPostingListSerializer,
    JobRecommendationSerializer,
    JobSearchParamsSerializer,
)


@extend_schema(parameters=[JobSearchParamsSerializer])
class JobPostingListView(generics.ListAPIView):
    """현재 모집 중인 채용 공고 목록."""

    serializer_class = JobPostingListSerializer
    queryset = JobPosting.objects.none()

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return self.queryset

        params = JobSearchParamsSerializer(data=self.request.query_params.dict())
        params.is_valid(raise_exception=True)

        queryset = get_job_postings(self.request.user)

        queryset = filter_job_postings(
            queryset,
            params.validated_data,
        )

        return order_job_postings(
            queryset,
            params.validated_data.get("ordering", "latest"),
        )


class JobPostingDetailView(generics.RetrieveAPIView):
    """채용 공고 상세 및 사용자별 매칭 이유."""

    serializer_class = JobPostingDetailSerializer
    queryset = JobPosting.objects.none()

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return self.queryset

        return get_job_postings(
            self.request.user,
            active_only=False,
        ).prefetch_related(
            Prefetch(
                "posting_skills",
                queryset=JobPostingSkill.objects.select_related("skill").order_by("skill__slug"),
            )
        )


@extend_schema(parameters=[JobSearchParamsSerializer])
class JobRecommendationListView(generics.ListAPIView):
    """사용자별 매칭 점수 기반 채용 공고 추천."""

    serializer_class = JobRecommendationSerializer
    queryset = JobPosting.objects.none()

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return self.queryset

        params = JobSearchParamsSerializer(data=self.request.query_params.dict())
        params.is_valid(raise_exception=True)

        queryset = get_job_postings(self.request.user).filter(match_score__isnull=False)

        queryset = filter_job_postings(
            queryset,
            params.validated_data,
        )

        return order_job_postings(
            queryset,
            params.validated_data.get("ordering", "match"),
        )
