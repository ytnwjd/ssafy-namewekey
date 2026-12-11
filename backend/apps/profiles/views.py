"""프로필 API 뷰."""

from django.db.models import Prefetch
from drf_spectacular.utils import extend_schema
from rest_framework import generics
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.models import User
from apps.profiles.models import JobRole, Skill, UserDesiredRole, UserSkill
from apps.profiles.selectors import search_skills
from apps.profiles.serializers import (
    JobRoleSerializer,
    MyProfileSerializer,
    MyProfileUpdateSerializer,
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


def load_my_profile(user_id):
    """응답에 쓰는 사용자. 반 · 희망 직군 · 보유 기술을 한 번에 읽어 N+1을 막는다."""
    return (
        User.objects.select_related("classroom")
        .prefetch_related(
            Prefetch("desired_roles", UserDesiredRole.objects.select_related("job_role")),
            Prefetch("user_skills", UserSkill.objects.select_related("skill")),
        )
        .get(pk=user_id)
    )


class MyProfileView(APIView):
    """마이페이지 기본 정보 조회 · 수정. 승인된 사용자만 (기본 권한 IsApproved)."""

    @extend_schema(responses=MyProfileSerializer)
    def get(self, request):
        """내 기본 정보를 돌려준다."""
        return Response(MyProfileSerializer(load_my_profile(request.user.pk)).data)

    @extend_schema(request=MyProfileUpdateSerializer, responses=MyProfileSerializer)
    def patch(self, request):
        """보낸 필드만 바꾸고, 바뀐 기본 정보 전체를 돌려준다."""
        serializer = MyProfileUpdateSerializer(request.user, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(MyProfileSerializer(load_my_profile(request.user.pk)).data)
