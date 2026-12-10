"""위키 API 뷰."""

from django.db.models import F, OuterRef, Prefetch, Q, Subquery
from drf_spectacular.utils import extend_schema
from rest_framework.exceptions import NotFound
from rest_framework.generics import ListAPIView
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.models import User
from apps.common.permissions import MAX_BIGINT, ClassScopedMixin, is_root
from apps.profiles.models import UserDesiredRole, UserSkill
from apps.wiki.models import WikiDocument, WikiRevision
from apps.wiki.permissions import can_view_document
from apps.wiki.serializers import (
    WikiChildSectionSerializer,
    WikiDocumentSerializer,
    WikiMemberParamsSerializer,
    WikiMemberSerializer,
    WikiSectionUpdateSerializer,
)
from apps.wiki.services import section_payload, update_section


def get_visible_document(user, pk, queryset=None):
    """볼 수 있는 문서. 없거나 볼 수 없으면 404 (다른 반 문서가 있다는 것도 알리지 않는다)."""
    if pk > MAX_BIGINT:
        raise NotFound()

    queryset = WikiDocument.objects.all() if queryset is None else queryset
    document = queryset.filter(pk=pk).first()
    if document is None or not can_view_document(user, document):
        raise NotFound()

    return document


def owner_profile_prefetches():
    """프로필 헤더(희망 직군 · 기술)를 한 번에 읽는 prefetch."""
    return [
        Prefetch(
            "owner__desired_roles",
            queryset=UserDesiredRole.objects.select_related("job_role"),
        ),
        Prefetch("owner__user_skills", queryset=UserSkill.objects.select_related("skill")),
    ]


def member_documents():
    """목록에 나올 수 있는 개인 위키 (프로필 · 마지막 편집한 사람을 같이 읽는다)."""
    # 문서마다 가장 최근 편집 이력 하나 (아래 Subquery에서 [:1]로 맨 앞만 쓴다)
    latest = WikiRevision.objects.filter(document=OuterRef("pk")).order_by("-created_at", "-id")
    return (
        WikiDocument.objects.filter(
            # 기업 위키는 빼고, 지금 활동 중인(승인 · 활성) 사람의 위키만
            doc_type=WikiDocument.DocType.PERSONAL,
            deleted_at__isnull=True,
            owner__is_active=True,
            owner__status=User.Status.APPROVED,
        )
        .select_related("owner", "classroom")
        .prefetch_related(*owner_profile_prefetches())
        # 마지막으로 고친 사람을 카드마다 따로 조회하지 않게 한 쿼리에 붙인다 (N+1 방지)
        .annotate(
            last_editor_id=Subquery(latest.values("editor_id")[:1]),
            last_editor_name=Subquery(latest.values("editor__name")[:1]),
        )
    )


@extend_schema(tags=["wiki"])
class WikiMemberListView(ClassScopedMixin, ListAPIView):
    """반 구성원의 개인 위키 목록. 최근 편집순.

    - 같은 반 개인 위키만. 루트는 ?class_id=로 반을 고르고, 안 고르면 모든 반
    - 숨긴 문서는 주인 · 루트에게만, 탈퇴(비활성) · 승인 전 사용자의 문서는 빼고
    - ?q=로 이름 검색
    """

    serializer_class = WikiMemberSerializer
    # ClassScopedMixin이 이 queryset을 사용자 반(루트는 ?class_id=)으로 거른다
    queryset = member_documents()

    @extend_schema(parameters=[WikiMemberParamsSerializer])
    def get(self, request, *args, **kwargs):
        """카드 목록 (page 기본 20개)."""
        # 검색 조건을 먼저 검사해 잘못된 값은 400 VALIDATION_ERROR로 돌려준다
        params = WikiMemberParamsSerializer(data=request.query_params)
        params.is_valid(raise_exception=True)
        self.params = params.validated_data
        return super().get(request, *args, **kwargs)

    def get_queryset(self):
        """같은 반(ClassScopedMixin)의 볼 수 있는 개인 위키."""
        documents = super().get_queryset()

        user = self.request.user
        # 숨긴 위키는 주인 본인과 루트만 목록에서 본다
        if not is_root(user):
            documents = documents.filter(Q(is_hidden=False) | Q(owner=user))

        q = getattr(self, "params", {}).get("q", "").strip()
        if q:
            documents = documents.filter(owner__name__icontains=q)

        # 최근 편집순: updated_at은 내용을 고칠 때만 바뀐다 (조회 수 증가는 update()라 안 바뀜)
        # 같은 시각이면 나중에 만든 문서가 위로 (페이지가 넘어가도 순서가 흔들리지 않게)
        return documents.order_by("-updated_at", "-id")


@extend_schema(tags=["wiki"])
class WikiDocumentDetailView(APIView):
    """위키 문서 조회. 볼 때마다 조회 수가 1 오른다."""

    @extend_schema(responses=WikiDocumentSerializer)
    def get(self, request, pk):
        """프로필 헤더(개인) · 기업 정보(기업)와 섹션 목록을 돌려준다."""
        queryset = WikiDocument.objects.select_related("owner", "company").prefetch_related(
            *owner_profile_prefetches()
        )
        document = get_visible_document(request.user, pk, queryset)

        # 동시에 여러 명이 봐도 빠지지 않게 DB에서 더한다
        WikiDocument.objects.filter(pk=document.pk).update(view_count=F("view_count") + 1)
        document.view_count += 1

        top_sections, children = [], {}
        for section in document.sections.order_by("sort_order", "id"):
            if section.parent_id is None:
                top_sections.append(section)
            else:
                children.setdefault(section.parent_id, []).append(section)

        last_edit = (
            WikiRevision.objects.filter(document=document)
            .select_related("editor")
            .order_by("-created_at", "-id")
            .first()
        )

        context = {
            "user": request.user,
            "document": document,
            "sections": top_sections,
            "children": children,
            "last_edit": last_edit,
        }
        return Response(WikiDocumentSerializer(document, context=context).data)


@extend_schema(tags=["wiki"])
class WikiSectionDetailView(APIView):
    """위키 섹션 편집."""

    @extend_schema(request=WikiSectionUpdateSerializer, responses=WikiChildSectionSerializer)
    def patch(self, request, pk, section_id):
        """제목 · 본문 · 편집 권한을 고친다. version이 다르면 409 WIKI_EDIT_CONFLICT."""
        document = get_visible_document(request.user, pk)
        if section_id > MAX_BIGINT:
            raise NotFound()

        serializer = WikiSectionUpdateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        section = update_section(request.user, document, section_id, serializer.validated_data)
        return Response(section_payload(request.user, document, section))
