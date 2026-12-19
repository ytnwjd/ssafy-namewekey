"""관리자 API."""

from pathlib import PurePosixPath

from django.core.files.storage import default_storage
from django.db import IntegrityError, transaction
from django.db.models import Count, Q
from django.db.models.functions import Collate
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404
from django.utils import timezone
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, OpenApiResponse, extend_schema
from rest_framework import generics
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response

from apps.accounts.models import Classroom, User
from apps.adminpanel.serializers import (
    BannedWordCreateSerializer,
    BannedWordSerializer,
    ChatRoomAdminSerializer,
    ChatRoomCreateSerializer,
    ChatRoomUpdateSerializer,
    ClassMemberRoleSerializer,
    ClassMemberSerializer,
    CompanyBriefSerializer,
    CompanyOptionParamsSerializer,
    FeedbackAdminSerializer,
    FeedbackUpdateSerializer,
    NoticeAdminParamsSerializer,
    NoticeAdminSerializer,
    NoticeCreateSerializer,
    NoticeUpdateSerializer,
    SignupDecisionRequestSerializer,
    SignupDecisionResponseSerializer,
    SignupRequestSerializer,
)
from apps.chat.models import ChatRoom
from apps.chat.room_admin import create_room, update_room
from apps.chat.services import join_default_rooms
from apps.common.exceptions import BusinessError
from apps.common.models import BannedWord
from apps.common.permissions import ClassScopedMixin, IsClassLeader, IsRootAdmin, is_root
from apps.companies.models import Company, make_name_key
from apps.feedback.models import Feedback
from apps.main.models import Notice
from apps.wiki.services import create_personal_wiki

# 반마다 둘 수 있는 반장 수
CLASS_LEADER_LIMIT = 2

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

            # 승인과 같은 트랜잭션이라 위키 · 채팅방 참여에 실패하면 승인도 되돌린다
            if is_approved:
                create_personal_wiki(user)
                join_default_rooms(user)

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


class BannedWordListCreateView(generics.ListCreateAPIView):
    """금칙어 목록 · 추가.

    반장은 모든 반 단어(보기만)와 자기 반 단어를 보고, 자기 반 단어만 추가한다.
    루트는 모든 단어를 보고, 모든 반 단어(class_id null)나 특정 반 단어를 추가한다.
    """

    permission_classes = [IsClassLeader]
    queryset = BannedWord.objects.select_related("classroom", "created_by").order_by(
        "-created_at", "-id"
    )

    def get_serializer_class(self):
        """추가는 요청 모양이 다르다."""
        return BannedWordCreateSerializer if self.request.method == "POST" else BannedWordSerializer

    def get_queryset(self):
        """반장은 모든 반 단어와 자기 반 단어만."""
        queryset = super().get_queryset()
        user = self.request.user
        if getattr(self, "swagger_fake_view", False) or is_root(user):
            return queryset
        return queryset.filter(Q(classroom__isnull=True) | Q(classroom_id=user.classroom_id))

    @extend_schema(
        responses={
            201: BannedWordSerializer,
            409: OpenApiResponse(description="이미 있는 금칙어 (BANNED_WORD_DUPLICATED)"),
        },
    )
    def post(self, request):
        """금칙어를 추가한다. 같은 적용 범위에 같은 단어가 있으면 409."""
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        user = request.user
        # 반장이 보낸 class_id는 무시하고 자기 반으로 넣는다
        classroom = data["classroom"] if is_root(user) else user.classroom

        duplicated = BusinessError("BANNED_WORD_DUPLICATED", "이미 등록된 금칙어예요.", 409)
        if BannedWord.objects.filter(word=data["word"], classroom=classroom).exists():
            raise duplicated

        try:
            # 동시에 같은 단어를 넣으면 unique 제약에 걸린다
            with transaction.atomic():
                banned_word = BannedWord.objects.create(
                    word=data["word"], classroom=classroom, created_by=user
                )
        except IntegrityError as error:
            raise duplicated from error

        return Response(BannedWordSerializer(banned_word).data, status=201)


class BannedWordDeleteView(generics.GenericAPIView):
    """금칙어 삭제. 반장은 자기 반 단어만, 모든 반 단어는 루트만."""

    permission_classes = [IsClassLeader]
    queryset = BannedWord.objects.all()

    @extend_schema(responses={200: OpenApiResponse(description="data: null")})
    def delete(self, request, pk):
        """지우고 data: null을 돌려준다. 다른 반 단어는 404, 모든 반 단어를 반장이 지우면 403."""
        self.get_object().delete()
        return Response(None)


def class_members(classroom_id):
    """반장 지정 대상: 그 반의 승인된 활성 구성원 (루트는 반이 없어 빠진다)."""
    return User.objects.filter(
        classroom_id=classroom_id,
        status=User.Status.APPROVED,
        is_active=True,
        role__in=[User.Role.MEMBER, User.Role.LEADER],
    )


class ClassMemberListView(generics.ListAPIView):
    """반 구성원 목록. 루트만, 반장 먼저 · 이름순."""

    permission_classes = [IsRootAdmin]
    serializer_class = ClassMemberSerializer
    pagination_class = None  # 한 반은 수십 명이라 나누지 않는다

    @extend_schema(responses={200: ClassMemberSerializer(many=True)})
    def get(self, request, *args, **kwargs):
        """반이 없으면 404."""
        get_object_or_404(Classroom, pk=kwargs["pk"])
        return super().get(request, *args, **kwargs)

    def get_queryset(self):
        """반장이 먼저 오도록 역할순으로 정렬한다 (leader < member)."""
        if getattr(self, "swagger_fake_view", False):
            return User.objects.none()
        return class_members(self.kwargs["pk"]).order_by("role", "name", "id")


class ClassMemberRoleView(generics.GenericAPIView):
    """반장 지정 · 해제. 루트만, 반마다 반장은 2명까지."""

    permission_classes = [IsRootAdmin]
    serializer_class = ClassMemberRoleSerializer

    @extend_schema(
        responses={
            200: ClassMemberSerializer,
            404: OpenApiResponse(description="반이 없거나 그 반의 승인된 구성원이 아님"),
            409: OpenApiResponse(description="반장이 이미 2명 (CLASS_LEADER_LIMIT)"),
        },
    )
    def patch(self, request, pk, user_id):
        """역할을 바꾸고 바뀐 구성원을 돌려준다. 같은 역할이면 그대로 둔다."""
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        role = serializer.validated_data["role"]

        with transaction.atomic():
            # 두 루트가 같은 반에 동시에 지정해도 2명을 넘지 않게 반을 잠근다
            classroom = get_object_or_404(Classroom.objects.select_for_update(), pk=pk)
            member = get_object_or_404(class_members(classroom.pk), pk=user_id)

            if role == User.Role.LEADER and member.role != User.Role.LEADER:
                leaders = class_members(classroom.pk).filter(role=User.Role.LEADER).count()
                if leaders >= CLASS_LEADER_LIMIT:
                    raise BusinessError(
                        "CLASS_LEADER_LIMIT",
                        f"반장은 반마다 {CLASS_LEADER_LIMIT}명까지 지정할 수 있어요.",
                        409,
                    )

            if member.role != role:
                member.role = role
                member.save(update_fields=["role", "updated_at"])

        return Response(ClassMemberSerializer(member).data)


@extend_schema(
    parameters=[
        OpenApiParameter("class_id", int, description="루트만. 없으면 모든 반"),
        NoticeAdminParamsSerializer,
    ],
)
class NoticeListCreateView(ClassScopedMixin, generics.ListCreateAPIView):
    """공지 관리 목록 · 등록.

    반장은 모든 반 공지(보기만)와 자기 반 공지를 보고, 자기 반 공지만 등록한다.
    루트는 모든 공지를 보고(?class_id=로 반 고르기), 모든 반 공지(class_id null)도 등록한다.
    """

    permission_classes = [IsClassLeader]
    queryset = Notice.objects.select_related("classroom", "author")

    def get_serializer_class(self):
        """등록은 요청 모양이 다르다."""
        return NoticeCreateSerializer if self.request.method == "POST" else NoticeAdminSerializer

    def get_queryset(self):
        """게시 중 먼저 → 고정 먼저 → 최신순."""
        queryset = Notice.objects.select_related("classroom", "author")
        if getattr(self, "swagger_fake_view", False):
            return queryset.none()

        user = self.request.user
        if is_root(user):
            class_id = self._get_class_id_param()
            if class_id is not None:
                queryset = queryset.filter(classroom_id=class_id)
        else:
            # 반장은 모든 반 공지도 본다 (고치지는 못한다)
            queryset = queryset.filter(
                Q(classroom__isnull=True) | Q(classroom_id=user.classroom_id)
            )

        params = NoticeAdminParamsSerializer(data=self.request.query_params)
        params.is_valid(raise_exception=True)
        if params.validated_data["is_active"] is not None:
            queryset = queryset.filter(is_active=params.validated_data["is_active"])

        return queryset.order_by("-is_active", "-is_pinned", "-created_at", "-id")

    @extend_schema(responses={201: NoticeAdminSerializer})
    def post(self, request):
        """공지를 등록한다."""
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        user = request.user
        classroom = data.pop("classroom")
        # 반장이 보낸 class_id는 무시하고 자기 반으로 넣는다
        if not is_root(user):
            classroom = user.classroom

        notice = Notice.objects.create(classroom=classroom, author=user, **data)
        return Response(NoticeAdminSerializer(notice).data, status=201)


class NoticeUpdateView(generics.GenericAPIView):
    """공지 수정 · 내리기. 반장은 자기 반 공지만, 모든 반 공지는 루트만."""

    permission_classes = [IsClassLeader]
    queryset = Notice.objects.select_related("classroom", "author")
    serializer_class = NoticeUpdateSerializer

    @extend_schema(responses=NoticeAdminSerializer)
    def patch(self, request, pk):
        """보낸 필드만 바꾼다. 다른 반 공지는 404, 모든 반 공지를 반장이 고치면 403."""
        notice = self.get_object()
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        for field, value in serializer.validated_data.items():
            setattr(notice, field, value)
        notice.save()

        return Response(NoticeAdminSerializer(notice).data)


# 기업 검색 결과는 이만큼만 준다 (고르는 용도)
COMPANY_OPTION_LIMIT = 20


def admin_rooms():
    """채팅방 관리에서 보는 방. 참여자 수를 붙인다."""
    return ChatRoom.objects.select_related("classroom", "company", "created_by").annotate(
        member_count=Count("members")
    )


@extend_schema(
    parameters=[OpenApiParameter("class_id", int, description="루트만. 없으면 모든 반")],
)
class ChatRoomAdminListCreateView(ClassScopedMixin, generics.ListCreateAPIView):
    """채팅방 관리 목록 · 만들기. 반장은 자기 반, 루트는 모든 반."""

    permission_classes = [IsClassLeader]

    def get_queryset(self):
        """열린 방 먼저 → 반 → 기본 방 먼저 → 만든 순."""
        self.queryset = admin_rooms()
        return super().get_queryset().order_by("is_archived", "classroom_id", "-is_default", "id")

    def get_serializer_class(self):
        """만들기는 요청 모양이 다르다."""
        return (
            ChatRoomCreateSerializer if self.request.method == "POST" else ChatRoomAdminSerializer
        )

    @extend_schema(responses={201: ChatRoomAdminSerializer})
    def post(self, request):
        """채팅방을 만든다. 루트는 반을 골라야 한다."""
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        classroom = data.pop("classroom")

        user = request.user
        if not is_root(user):
            classroom = user.classroom
        elif classroom is None:
            raise ValidationError({"class_id": ["채팅방을 만들 반을 골라 주세요."]})

        room = create_room(user, classroom, data)
        return Response(ChatRoomAdminSerializer(admin_rooms().get(pk=room.pk)).data, status=201)


class ChatRoomAdminUpdateView(generics.GenericAPIView):
    """채팅방 고치기 · 닫기. 반장은 자기 반 방만 (다른 반은 404)."""

    permission_classes = [IsClassLeader]
    serializer_class = ChatRoomUpdateSerializer

    def get_queryset(self):
        """참여자 수가 붙은 방."""
        return admin_rooms()

    @extend_schema(responses=ChatRoomAdminSerializer)
    def patch(self, request, pk):
        """보낸 필드만 바꾸고 바뀐 방을 돌려준다."""
        room = self.get_object()
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        update_room(room, serializer.validated_data)
        return Response(ChatRoomAdminSerializer(admin_rooms().get(pk=room.pk)).data)


class CompanyOptionListView(generics.GenericAPIView):
    """기업방을 만들 때 고를 기업. 이름 일부로 찾고, 이름순 20개까지 (페이지 없음)."""

    permission_classes = [IsClassLeader]
    serializer_class = CompanyBriefSerializer

    @extend_schema(
        parameters=[CompanyOptionParamsSerializer], responses=CompanyBriefSerializer(many=True)
    )
    def get(self, request):
        """숨긴 기업은 빼고 찾는다."""
        params = CompanyOptionParamsSerializer(data=request.query_params)
        params.is_valid(raise_exception=True)
        companies = Company.objects.filter(is_hidden=False)
        query = params.validated_data["q"].strip()
        if query:
            # 띄어쓰기 · 대소문자가 달라도 찾는다 (예: lgcns → LG CNS)
            key = make_name_key(query)
            condition = Q(name__icontains=query)
            if key:
                condition |= Q(name_key__contains=key)
            companies = companies.filter(condition)
        # 한글 이름이 가나다순으로 오도록 바이트 순 정렬 (기업 목록과 같다)
        companies = companies.order_by(Collate("name", "C"), "id")[:COMPANY_OPTION_LIMIT]
        return Response(CompanyBriefSerializer(companies, many=True).data)
