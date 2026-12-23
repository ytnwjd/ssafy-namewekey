"""채용 공고 조회 및 개인 맞춤 추천 API."""

from django.db.models import Prefetch, Q
from django.shortcuts import get_object_or_404
from django.utils import timezone
from drf_spectacular.utils import extend_schema
from rest_framework import generics, status
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.jobs.models import JobPosting, JobPostingSkill, JobScrap
from apps.jobs.selectors import (
    filter_job_postings,
    get_job_postings,
    get_recommended_job_postings,
    get_scrapped_job_postings,
    order_job_postings,
)
from apps.jobs.serializers import (
    JobPostingDetailSerializer,
    JobPostingListSerializer,
    JobRecommendationSerializer,
    JobScrapListSerializer,
    JobScrapMemoSerializer,
    JobScrapSearchParamsSerializer,
    JobScrapSerializer,
    JobSearchParamsSerializer,
)


@extend_schema(parameters=[JobSearchParamsSerializer])
class JobPostingListView(generics.ListAPIView):
    """채용 공고 목록 및 모집 상태별 검색."""

    serializer_class = JobPostingListSerializer
    queryset = JobPosting.objects.none()

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return self.queryset

        params = JobSearchParamsSerializer(data=self.request.query_params.dict())
        params.is_valid(raise_exception=True)

        queryset = get_job_postings(
            self.request.user,
            active_only=False,
        ).filter(
            Q(posted_at__lte=timezone.now()) | Q(posted_at__isnull=True),
            is_closed=params.validated_data["is_closed"],
        )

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

        return (
            get_job_postings(
                self.request.user,
                active_only=False,
            )
            .select_related("company")
            .prefetch_related(
                Prefetch(
                    "posting_skills",
                    queryset=JobPostingSkill.objects.select_related("skill").order_by(
                        "skill__slug"
                    ),
                )
            )
        )


@extend_schema(parameters=[JobSearchParamsSerializer])
class JobRecommendationListView(generics.ListAPIView):
    """사용자 프로필 및 매칭 점수 기반 적격 채용 공고 추천."""

    serializer_class = JobRecommendationSerializer
    queryset = JobPosting.objects.none()

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return self.queryset

        params = JobSearchParamsSerializer(data=self.request.query_params.dict())
        params.is_valid(raise_exception=True)

        queryset = get_recommended_job_postings(self.request.user).prefetch_related(
            Prefetch("posting_skills", queryset=JobPostingSkill.objects.select_related("skill"))
        )

        if params.validated_data["is_closed"]:
            return queryset.none()

        queryset = filter_job_postings(
            queryset,
            params.validated_data,
        )

        return order_job_postings(
            queryset,
            params.validated_data.get("ordering", "match"),
        )


@extend_schema(parameters=[JobScrapSearchParamsSerializer])
class JobScrapListView(generics.ListAPIView):
    """현재 사용자의 채용 공고 스크랩 목록."""

    serializer_class = JobScrapListSerializer
    queryset = JobPosting.objects.none()

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return self.queryset

        params = JobScrapSearchParamsSerializer(
            data=self.request.query_params.dict(),
        )
        params.is_valid(raise_exception=True)

        return get_scrapped_job_postings(
            self.request.user,
            ordering=params.validated_data["ordering"],
        )


class JobScrapView(APIView):
    """채용 공고 스크랩 등록, 해제 및 메모 수정."""

    @extend_schema(
        request=None,
        responses={
            200: JobScrapSerializer,
            201: JobScrapSerializer,
        },
    )
    def post(self, request, pk):
        posting = get_object_or_404(
            JobPosting,
            pk=pk,
        )

        scrap, created = JobScrap.objects.get_or_create(
            user=request.user,
            job_posting=posting,
        )

        response_status = status.HTTP_201_CREATED if created else status.HTTP_200_OK

        return Response(
            JobScrapSerializer(scrap).data,
            status=response_status,
        )

    @extend_schema(
        request=None,
        responses={200: None},
    )
    def delete(self, request, pk):
        get_object_or_404(JobPosting, pk=pk)

        JobScrap.objects.filter(
            user=request.user,
            job_posting_id=pk,
        ).delete()

        return Response(
            None,
            status=status.HTTP_200_OK,
        )

    @extend_schema(
        request=JobScrapMemoSerializer,
        responses={200: JobScrapSerializer},
    )
    def patch(self, request, pk):
        scrap = get_object_or_404(
            JobScrap,
            user=request.user,
            job_posting_id=pk,
        )

        serializer = JobScrapMemoSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        scrap.memo = serializer.validated_data["memo"]

        scrap.save(update_fields=["memo", "updated_at"])

        return Response(
            JobScrapSerializer(scrap).data,
            status=status.HTTP_200_OK,
        )
