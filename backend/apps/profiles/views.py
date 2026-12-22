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
from apps.common.exceptions import BusinessError
from apps.jobs.matching import refresh_user_matches_safely
from apps.profiles.images import (
    delete_profile_image,
    delete_profile_image_on_commit,
    open_profile_image,
    save_profile_image,
)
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
    MySkillAddedSerializer,
    MySkillCreateSerializer,
    MySkillUpdateSerializer,
    ProfileImageUploadSerializer,
    SkillSearchParamsSerializer,
    SkillSearchSerializer,
)
from apps.wiki.services import add_skill_subsections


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
        if "desired_roles" in serializer.validated_data:
            # 희망 직군이 바뀌면 직군 일치 가산점이 달라진다
            refresh_user_matches_safely(request.user)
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
    옛 파일 삭제는 커밋 뒤에 robust로 돌려, 실패해도 새 파일은 지우지 않는다.
    """
    try:
        with transaction.atomic():
            locked = User.objects.select_for_update().only("profile_image").get(pk=user.pk)
            old_path = locked.profile_image
            locked.profile_image = new_path
            locked.save(update_fields=["profile_image", "updated_at"])
            delete_profile_image_on_commit(old_path)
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


# 가입 때와 같은 한도 (apps.accounts.signup.MAX_SKILLS)
MAX_SKILLS = 30


def lock_me(user):
    """내 사용자 행을 잠근다. 같은 사람의 보유 기술 요청이 동시에 와도 하나씩 처리한다."""
    User.objects.select_for_update().filter(pk=user.pk).exists()


def my_skill_or_404(user, slug):
    """내 보유 기술 하나. 없으면 404."""
    found = UserSkill.objects.filter(user=user, skill__slug=slug).first()
    if found is None:
        raise BusinessError("PROFILE_SKILL_NOT_FOUND", "보유 기술에 없는 기술이에요.", 404)
    return found


class MySkillListView(APIView):
    """보유 기술 추가."""

    @extend_schema(request=MySkillCreateSerializer, responses={201: MySkillAddedSerializer})
    def post(self, request):
        """보유 기술을 하나 추가하고, 내 위키 취준 현황 아래에 그 기술의 하위 섹션을 만든다.

        이미 있는 기술은 409, 30개를 넘으면 400. 같은 제목의 하위 섹션이 이미 있으면
        새로 만들지 않는다 (지웠다 다시 추가한 기술은 전에 쓴 섹션을 그대로 쓴다).
        """
        serializer = MySkillCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        skill = serializer.validated_data["skill_slug"]
        user = request.user

        with transaction.atomic():
            lock_me(user)
            mine = UserSkill.objects.filter(user=user)
            if mine.filter(skill=skill).exists():
                raise BusinessError("PROFILE_SKILL_DUPLICATED", "이미 보유 기술에 있어요.", 409)
            if mine.count() >= MAX_SKILLS:
                raise BusinessError(
                    "PROFILE_SKILL_LIMIT", f"보유 기술은 {MAX_SKILLS}개까지 등록할 수 있어요.", 400
                )
            UserSkill.objects.create(
                user=user, skill=skill, level=serializer.validated_data["level"]
            )
            added = add_skill_subsections(user, [skill.name])
        refresh_user_matches_safely(user)

        # 화면이 "위키에도 섹션이 생겼어요"를 실제로 만들었을 때만 안내하게 같이 준다
        data = MySkillAddedSerializer(
            load_my_profile(user.pk), context={"wiki_section_added": bool(added)}
        ).data
        return Response(data, status=201)


class MySkillDetailView(APIView):
    """보유 기술 숙련도 변경 · 삭제."""

    @extend_schema(request=MySkillUpdateSerializer, responses=MyProfileSerializer)
    def patch(self, request, slug):
        """숙련도를 바꾼다."""
        serializer = MySkillUpdateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        with transaction.atomic():
            lock_me(request.user)
            found = my_skill_or_404(request.user, slug)
            found.level = serializer.validated_data["level"]
            found.save(update_fields=["level", "updated_at"])
        refresh_user_matches_safely(request.user)

        return Response(MyProfileSerializer(load_my_profile(request.user.pk)).data)

    @extend_schema(responses=MyProfileSerializer)
    def delete(self, request, slug):
        """보유 기술에서 뺀다. 위키 하위 섹션은 내가 쓴 내용이 있을 수 있어 지우지 않는다."""
        with transaction.atomic():
            lock_me(request.user)
            my_skill_or_404(request.user, slug).delete()
        refresh_user_matches_safely(request.user)

        return Response(MyProfileSerializer(load_my_profile(request.user.pk)).data)
