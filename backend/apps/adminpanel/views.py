"""관리자 API."""

from pathlib import PurePosixPath

from django.core.files.storage import default_storage
from django.db import transaction
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404
from django.utils import timezone
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, OpenApiResponse, extend_schema
from rest_framework import generics
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response

from apps.accounts.models import User
from apps.adminpanel.serializers import (
    FeedbackAdminSerializer,
    FeedbackUpdateSerializer,
    SignupDecisionRequestSerializer,
    SignupDecisionResponseSerializer,
    SignupRequestSerializer,
)
from apps.common.exceptions import BusinessError
from apps.common.permissions import ClassScopedMixin, IsClassLeader, IsRootAdmin
from apps.feedback.models import Feedback
from apps.wiki.services import create_personal_wiki

# 저장된 스크린샷 확장자 → 응답 Content-Type
SCREENSHOT_TYPES = {".png": "image/png", ".jpg": "image/jpeg", ".webp": "image/webp"}


@extend_schema(
    parameters=[OpenApiParameter("class_id", int, description="루트만. 없으면 모든 반")],
)
class SignupRequestListView(ClassScopedMixin, generics.ListAPIView):
    """가입 승인 대기 목록. 반장은 자기 반, 루트는 모든 반."""

    permission_classes = [IsClassLeader]
    serializer_class = SignupRequestSerializer
    queryset = (
        User.objects.filter(status=User.Status.PENDING, is_active=True)
        .select_related("classroom")
        .order_by("-created_at", "-id")
    )


class SignupDecisionView(ClassScopedMixin, generics.GenericAPIView):
    """가입 승인 · 거절. 한 번 처리한 신청은 다시 처리할 수 없다."""

    permission_classes = [IsClassLeader]
    serializer_class = SignupDecisionRequestSerializer
    queryset = User.objects.filter(is_active=True)

    @extend_schema(
        responses={
            200: SignupDecisionResponseSerializer,
            409: OpenApiResponse(description="이미 처리된 신청 (SIGNUP_ALREADY_REVIEWED)"),
        },
    )
    def post(self, request, pk):
        """신청을 승인하거나 거절하고 처리한 사람과 시각을 남긴다."""
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        with transaction.atomic():
            # 두 관리자가 동시에 처리해도 먼저 잠근 쪽만 반영한다
            user = get_object_or_404(self.get_queryset().select_for_update(), pk=pk)
            self.check_object_permissions(request, user)
            if user.status != User.Status.PENDING:
                raise BusinessError("SIGNUP_ALREADY_REVIEWED", "이미 처리된 가입 신청이에요.", 409)

            is_approved = data["decision"] == SignupDecisionRequestSerializer.APPROVE
            user.status = User.Status.APPROVED if is_approved else User.Status.REJECTED
            user.rejected_reason = data["rejected_reason"]
            user.reviewed_by = request.user
            user.reviewed_at = timezone.now()
            user.save(
                update_fields=[
                    "status",
                    "rejected_reason",
                    "reviewed_by",
                    "reviewed_at",
                    "updated_at",
                ]
            )

            # 승인과 같은 트랜잭션이라 위키를 못 만들면 승인도 되돌린다
            if is_approved:
                create_personal_wiki(user)

        return Response(SignupDecisionResponseSerializer(user).data)


@extend_schema(
    parameters=[
        OpenApiParameter("status", str, enum=Feedback.Status.values, description="없으면 전체"),
        OpenApiParameter("class_id", int, description="없으면 모든 반"),
    ],
)
class FeedbackListView(ClassScopedMixin, generics.ListAPIView):
    """피드백 목록. 루트만, 최신순."""

    permission_classes = [IsRootAdmin]
    serializer_class = FeedbackAdminSerializer
    queryset = Feedback.objects.select_related("user", "classroom", "handled_by").order_by(
        "-created_at", "-id"
    )

    def get_queryset(self):
        """?status=로 처리 상태를 고른다. 모르는 값이면 400."""
        queryset = super().get_queryset()
        status = self.request.query_params.get("status")
        if not status:
            return queryset

        if status not in Feedback.Status.values:
            raise ValidationError({"status": ["new · checked · done 중 하나여야 해요."]})

        return queryset.filter(status=status)


class FeedbackUpdateView(generics.GenericAPIView):
    """피드백 처리 상태 · 메모 변경. 바꾼 관리자를 확인한 관리자로 남긴다."""

    permission_classes = [IsRootAdmin]
    serializer_class = FeedbackUpdateSerializer
    queryset = Feedback.objects.select_related("user", "classroom")

    @extend_schema(responses={200: FeedbackAdminSerializer})
    def patch(self, request, pk):
        """보낸 값만 바꾸고 바뀐 피드백을 돌려준다."""
        feedback = self.get_object()
        serializer = self.get_serializer(feedback, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        serializer.save(handled_by=request.user)

        return Response(FeedbackAdminSerializer(feedback).data)


class FeedbackScreenshotView(generics.GenericAPIView):
    """피드백 스크린샷 파일. 개인 정보가 찍혀 있을 수 있어 공개 주소 대신 루트에게만 준다."""

    permission_classes = [IsRootAdmin]
    queryset = Feedback.objects.all()

    @extend_schema(
        responses={
            (200, "image/*"): OpenApiResponse(OpenApiTypes.BINARY, description="PNG · JPG · WebP"),
            404: OpenApiResponse(description="피드백이나 스크린샷이 없음 (NOT_FOUND)"),
        },
    )
    def get(self, request, pk):
        """저장된 이미지를 그대로 내려준다. 브라우저에도 캐시하지 않는다."""
        path = self.get_object().screenshot
        content_type = SCREENSHOT_TYPES.get(PurePosixPath(path).suffix)
        # 서버가 만든 경로만 연다
        if not path.startswith("feedback/") or content_type is None:
            raise Http404

        try:
            file = default_storage.open(path, "rb")
        except FileNotFoundError as error:
            raise Http404 from error

        response = FileResponse(file, content_type=content_type)
        response["Cache-Control"] = "private, no-store"

        return response
