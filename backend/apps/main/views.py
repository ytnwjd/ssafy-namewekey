"""메인 화면 API."""

from django.db.models import Q
from drf_spectacular.utils import extend_schema
from rest_framework import generics

from apps.main.models import Notice
from apps.main.serializers import NoticeSerializer


@extend_schema(tags=["main"])
class NoticeListView(generics.ListAPIView):
    """게시 중인 공지. 모든 반 공지와 내 반 공지를 고정 먼저, 최신순으로."""

    serializer_class = NoticeSerializer

    def get_queryset(self):
        """루트처럼 반이 없으면 모든 반 공지만 본다."""
        scope = Q(classroom__isnull=True)
        classroom_id = self.request.user.classroom_id

        if classroom_id is not None:
            scope |= Q(classroom_id=classroom_id)

        return (
            Notice.objects.filter(scope, is_active=True)
            .select_related("classroom")
            .order_by("-is_pinned", "-created_at", "-id")
        )
