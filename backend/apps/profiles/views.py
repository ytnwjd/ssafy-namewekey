"""프로필 API 뷰."""

from django.db import transaction
from django.db.models import Prefetch
from django.http import FileResponse, Http404
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiResponse, extend_schema
from rest_framework import generics
from rest_framework.parsers import MultiPartParser
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.models import User
from apps.profiles.images import delete_profile_image, open_profile_image, save_profile_image
from apps.profiles.models import (
    JobRole,
    Skill,
    UserDesiredRole,
    UserInterestCompany,
    UserSkill,
)
from apps.profiles.selectors import search_skills
from apps.profiles.serializers import (
    JobRoleSerializer,
    MyInterestCompaniesUpdateSerializer,
    MyProfileSerializer,
    MyProfileUpdateSerializer,
    ProfileImageUploadSerializer,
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
    """응답에 쓰는 사용자. 반 · 희망 직군 · 보유 기술 · 관심 기업을 한 번에 읽어 N+1을 막는다."""
    return (
        User.objects.select_related("classroom")
        .prefetch_related(
            Prefetch("desired_roles", UserDesiredRole.objects.select_related("job_role")),
            Prefetch("user_skills", UserSkill.objects.select_related("skill")),
            Prefetch("interest_companies", UserInterestCompany.objects.select_related("company")),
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


class MyInterestCompaniesView(APIView):
    """관심 기업 저장. 승인된 사용자만 (기본 권한 IsApproved). 조회는 내 프로필 조회에 들어 있다."""

    @extend_schema(request=MyInterestCompaniesUpdateSerializer, responses=MyProfileSerializer)
    def put(self, request):
        """보낸 기업 목록으로 전체를 바꾸고, 바뀐 기본 정보 전체를 돌려준다."""
        serializer = MyInterestCompaniesUpdateSerializer(request.user, data=request.data)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(MyProfileSerializer(load_my_profile(request.user.pk)).data)


def replace_profile_image(user, new_path):
    """사진 경로를 바꾸고, 저장이 끝난 뒤에 옛 파일을 지운다.

    다른 요청이 그 사이 사진을 바꿨을 수 있어 행을 잠그고 옛 경로를 다시 읽는다.
    DB 저장이 실패하면 방금 만든 새 파일을 지워 고아 파일이 남지 않게 한다.
    """
    try:
        with transaction.atomic():
            locked = User.objects.select_for_update().only("profile_image").get(pk=user.pk)
            old_path = locked.profile_image
            locked.profile_image = new_path
            locked.save(update_fields=["profile_image", "updated_at"])
            transaction.on_commit(lambda: delete_profile_image(old_path))
    except Exception:
        delete_profile_image(new_path)
        raise


class MyProfileImageView(APIView):
    """프로필 사진 변경 · 삭제. 응답은 내 프로필 조회와 같은 모양."""

    parser_classes = [MultiPartParser]

    @extend_schema(request=ProfileImageUploadSerializer, responses=MyProfileSerializer)
    def put(self, request):
        """256px 정사각 WebP로 바꿔 저장한다. 옛 사진은 지운다."""
        serializer = ProfileImageUploadSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        replace_profile_image(request.user, save_profile_image(serializer.validated_data["image"]))
        return Response(MyProfileSerializer(load_my_profile(request.user.pk)).data)

    @extend_schema(request=None, responses=MyProfileSerializer)
    def delete(self, request):
        """사진을 지우고 이름 첫 글자 아바타로 돌린다. 사진이 없어도 200."""
        replace_profile_image(request.user, "")
        return Response(MyProfileSerializer(load_my_profile(request.user.pk)).data)


@extend_schema(
    responses={(200, "image/webp"): OpenApiResponse(OpenApiTypes.BINARY, description="WebP")}
)
class ProfileImageView(APIView):
    """프로필 사진 파일. <img>는 토큰을 못 보내서 로그인 없이 연다.

    파일 이름이 추측할 수 없는 uuid라 주소를 아는 사람만 볼 수 있다.
    사진을 바꾸면 이름도 바뀌므로 브라우저가 오래 캐시해도 된다.
    """

    authentication_classes = []
    permission_classes = [AllowAny]

    def get(self, request, name):
        """사진을 돌려준다. 없거나 이름 모양이 틀리면 404."""
        file = open_profile_image(name)
        if file is None:
            raise Http404
        response = FileResponse(file, content_type="image/webp")
        response["Cache-Control"] = "private, max-age=31536000, immutable"
        response["X-Content-Type-Options"] = "nosniff"
        return response
