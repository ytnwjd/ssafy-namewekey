"""관리자 API."""

from django.db import transaction
from django.shortcuts import get_object_or_404
from django.utils import timezone
from drf_spectacular.utils import OpenApiParameter, OpenApiResponse, extend_schema
from rest_framework import generics
from rest_framework.response import Response

from apps.accounts.models import User
from apps.adminpanel.serializers import (
    SignupDecisionRequestSerializer,
    SignupDecisionResponseSerializer,
    SignupRequestSerializer,
)
from apps.common.exceptions import BusinessError
from apps.common.permissions import ClassScopedMixin, IsClassLeader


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

        return Response(SignupDecisionResponseSerializer(user).data)
