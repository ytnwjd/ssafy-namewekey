"""위키 API 뷰."""

from django.db.models import F, OuterRef, Prefetch, Subquery
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import generics
from rest_framework.exceptions import NotFound
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.common.exceptions import BusinessError
from apps.common.pagination import CursorPagination
from apps.common.permissions import MAX_BIGINT
from apps.profiles.models import UserDesiredRole, UserSkill
from apps.wiki.models import WikiDocument, WikiRevision
from apps.wiki.permissions import can_view_document
from apps.wiki.serializers import (
    WikiChildSectionSerializer,
    WikiCompareParamsSerializer,
    WikiCompareSerializer,
    WikiDocumentSerializer,
    WikiRevisionListParamsSerializer,
    WikiRevisionSerializer,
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


@extend_schema(tags=["wiki"])
class WikiDocumentDetailView(APIView):
    """위키 문서 조회. 볼 때마다 조회 수가 1 오른다."""

    @extend_schema(responses=WikiDocumentSerializer)
    def get(self, request, pk):
        """프로필 헤더(개인) · 기업 정보(기업)와 섹션 목록을 돌려준다."""
        queryset = WikiDocument.objects.select_related("owner", "company").prefetch_related(
            Prefetch(
                "owner__desired_roles",
                queryset=UserDesiredRole.objects.select_related("job_role"),
            ),
            Prefetch("owner__user_skills", queryset=UserSkill.objects.select_related("skill")),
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


def visible_revisions(document):
    """문서에서 이력으로 볼 수 있는 버전.

    숨긴 상위 섹션의 하위 섹션은 문서 조회에서도 통째로 안 보이므로 이력에서도 뺀다.
    (숨긴 섹션 자신의 이력은 보이되, 본문은 serializer가 null로 보낸다)
    """
    return (
        WikiRevision.objects.filter(document=document)
        .exclude(section__parent__is_hidden=True)
        .select_related("section", "editor")
    )


class WikiRevisionPagination(CursorPagination):
    """편집 이력. 최근 편집부터 30개씩."""

    page_size = 30


@extend_schema(
    tags=["wiki"],
    parameters=[OpenApiParameter("section_id", int, description="이 섹션의 이력만")],
)
class WikiRevisionListView(generics.ListAPIView):
    """편집 이력 목록. 문서를 볼 수 있는 사람이면 누구나."""

    serializer_class = WikiRevisionSerializer
    pagination_class = WikiRevisionPagination

    def get_queryset(self):
        """문서 권한을 먼저 확인하고, 버전마다 같은 섹션의 바로 앞 버전 id를 붙인다."""
        if getattr(self, "swagger_fake_view", False):
            return WikiRevision.objects.none()

        document = get_visible_document(self.request.user, self.kwargs["pk"])

        params = WikiRevisionListParamsSerializer(data=self.request.query_params.dict())
        params.is_valid(raise_exception=True)

        # 권한만 바꾼 저장은 이력이 없어 version이 건너뛸 수 있다.
        # 그래서 version - 1이 아니라 "더 작은 version 중 가장 큰 것"을 앞 버전으로 본다
        previous = (
            WikiRevision.objects.filter(
                section_id=OuterRef("section_id"), version__lt=OuterRef("version")
            )
            .order_by("-version")
            .values("id")[:1]
        )
        revisions = visible_revisions(document).annotate(previous_id=Subquery(previous))

        section_id = params.validated_data.get("section_id")
        if section_id is not None:
            revisions = revisions.filter(section_id=section_id)

        return revisions


@extend_schema(tags=["wiki"])
class WikiRevisionCompareView(APIView):
    """같은 섹션의 두 버전 비교."""

    @extend_schema(
        parameters=[
            OpenApiParameter("from", int, required=True, description="비교 기준 버전 id"),
            OpenApiParameter("to", int, required=True, description="비교할 버전 id"),
        ],
        responses=WikiCompareSerializer,
    )
    def get(self, request, pk):
        """두 버전의 제목 · 본문을 그대로 돌려준다. 이 문서의 버전이 아니면 404."""
        document = get_visible_document(request.user, pk)

        params = WikiCompareParamsSerializer(data=request.query_params.dict())
        params.is_valid(raise_exception=True)
        from_id, to_id = params.validated_data["from"], params.validated_data["to"]

        found = {
            revision.pk: revision
            for revision in visible_revisions(document).filter(pk__in=[from_id, to_id])
        }
        if from_id not in found or to_id not in found:
            raise NotFound()

        old, new = found[from_id], found[to_id]

        # 다른 섹션끼리는 diff가 의미가 없다
        if old.section_id != new.section_id:
            raise BusinessError(
                "WIKI_COMPARE_INVALID", "같은 섹션의 버전끼리만 비교할 수 있어요.", 400
            )

        data = {"section": old.section, "from": old, "to": new}
        return Response(WikiCompareSerializer(data).data)
