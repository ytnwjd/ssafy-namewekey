"""프로필 API 뷰."""

from rest_framework import generics
from rest_framework.permissions import AllowAny

from apps.profiles.models import JobRole
from apps.profiles.serializers import JobRoleSerializer


class JobRoleListView(generics.ListAPIView):
    """페이지 구분 없이 공개 직군 목록을 반환한다."""

    authentication_classes = []
    permission_classes = [AllowAny]
    pagination_class = None
    serializer_class = JobRoleSerializer
    queryset = JobRole.objects.order_by("sort_order", "id")
