"""프로필 API 뷰."""

from drf_spectacular.utils import extend_schema
from rest_framework import generics
from rest_framework.permissions import AllowAny

from apps.profiles.models import JobRole, Skill
from apps.profiles.selectors import search_skills
from apps.profiles.serializers import (
    JobRoleSerializer,
    SkillSearchParamsSerializer,
    SkillSearchSerializer,
)


class JobRoleListView(generics.ListAPIView):
    """페이지 구분 없이 공개 직군 목록을 반환한다."""

    authentication_classes = []
    permission_classes = [AllowAny]
    pagination_class = None
    serializer_class = JobRoleSerializer
    queryset = JobRole.objects.order_by("sort_order", "id")


@extend_schema(parameters=[SkillSearchParamsSerializer])
class SkillSearchView(generics.ListAPIView):
    """가입 및 보유 기술 등록에 사용하는 공개 스킬 검색."""

    authentication_classes = []
    permission_classes = [AllowAny]
    pagination_class = None
    serializer_class = SkillSearchSerializer
    queryset = Skill.objects.none()

    def get_queryset(self):
        """실제 요청의 파라미터를 검증한 뒤 검색한다."""

        if getattr(self, "swagger_fake_view", False):
            return self.queryset
        params = SkillSearchParamsSerializer(data=self.request.query_params.dict())
        params.is_valid(raise_exception=True)
        return search_skills(params.validated_data["q"], params.validated_data["limit"])
