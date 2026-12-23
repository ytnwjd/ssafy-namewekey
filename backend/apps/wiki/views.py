"""위키 API 뷰."""

from django.db.models import Case, Exists, F, OuterRef, Prefetch, Q, Subquery, Value, When
from django.db.models.functions import Collate
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import generics, status
from rest_framework.exceptions import NotFound
from rest_framework.generics import ListAPIView
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.masking import masking_enabled
from apps.accounts.models import User
from apps.common.exceptions import BusinessError
from apps.common.pagination import CursorPagination
from apps.common.permissions import MAX_BIGINT, ClassScopedMixin, is_root
from apps.profiles.models import UserDesiredRole, UserSkill
from apps.wiki.models import WikiDocument, WikiRevision
from apps.wiki.permissions import can_hide_revision, can_view_document
from apps.wiki.serializers import (
    WikiChildSectionSerializer,
    WikiCompareParamsSerializer,
    WikiCompareSerializer,
    WikiDocumentSerializer,
    WikiMemberParamsSerializer,
    WikiMemberSerializer,
    WikiRevisionListParamsSerializer,
    WikiRevisionSerializer,
    WikiSectionCreateSerializer,
    WikiSectionOrderSerializer,
    WikiSectionUpdateSerializer,
)
from apps.wiki.services import (
    COMPANY_CREATED_SUMMARY,
    add_subsection,
    delete_subsection,
    hide_revision,
    reorder_subsections,
    section_payload,
    update_section,
)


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


def mine_first_by_name(documents, user):
    """내 위키를 맨 앞에, 나머지는 가나다순 (위키 목록 · 홈 우리 반 친구들이 같이 쓴다).

    이름순은 12/13 결정: 편집할 때마다 카드 순서가 바뀌지 않게. 이름이 같으면 먼저 만든 문서가
    위로 (페이지가 넘어가도 순서가 흔들리지 않게).
    DB 기본 정렬 규칙(en_US 등)은 OS마다 한글 순서가 달라서 "C"(유니코드 순)로 고정한다.
    한글 음절은 유니코드에 가나다순으로 놓여 있어 C 순서가 곧 가나다순이다.
    """
    is_mine = Case(When(owner=user, then=Value(0)), default=Value(1))
    return documents.order_by(is_mine, Collate("owner__name", "C"), "id")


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
            # 시연 마스킹 때 고친 사람 이름을 가릴지 정한다
            last_editor_consented=Subquery(latest.values("editor__is_demo_consented")[:1]),
        )
    )


@extend_schema(tags=["wiki"])
class WikiMemberListView(ClassScopedMixin, ListAPIView):
    """반 구성원의 개인 위키 목록. 이름순.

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
            # 시연 마스킹 때 이름으로 찾으면 가린 카드가 누구인지 드러나서, 동의한 사람만 찾는다
            if masking_enabled():
                documents = documents.filter(owner__is_demo_consented=True)

        # 페이지로 나뉘므로 화면이 아니라 여기서 정렬해야 내 위키가 첫 페이지 맨 앞에 온다
        return mine_first_by_name(documents, user)


@extend_schema(tags=["wiki"])
class WikiDocumentDetailView(APIView):
    """위키 문서 조회. 볼 때마다 조회 수가 1 오른다 (편집 화면이 부를 때는 빼고)."""

    @extend_schema(responses=WikiDocumentSerializer)
    def get(self, request, pk):
        """프로필 헤더(개인) · 기업 정보(기업)와 섹션 목록을 돌려준다."""
        queryset = WikiDocument.objects.select_related("owner", "company").prefetch_related(
            *owner_profile_prefetches()
        )
        document = get_visible_document(request.user, pk, queryset)

        # 동시에 여러 명이 봐도 빠지지 않게 DB에서 더한다.
        # 섹션 편집 화면이 문서를 불러올 때(?purpose=edit)는 보는 게 아니라서 세지 않는다
        if request.query_params.get("purpose") != "edit":
            WikiDocument.objects.filter(pk=document.pk).update(view_count=F("view_count") + 1)
            document.view_count += 1

        top_sections, children = [], {}
        sections = document.sections.select_related("last_edited_by")
        for section in sections.order_by("sort_order", "id"):
            if section.parent_id is None:
                top_sections.append(section)
            else:
                children.setdefault(section.parent_id, []).append(section)

        # 시드 기업 위키를 처음 열 때 만든 첫 버전(편집자 없음)은 사람이 고친 게 아니라 빼고 본다
        last_edit = (
            WikiRevision.objects.filter(document=document)
            .exclude(editor__isnull=True, version=1, summary=COMPANY_CREATED_SUMMARY)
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
class WikiSectionListView(APIView):
    """하위 섹션 추가."""

    @extend_schema(request=WikiSectionCreateSerializer, responses={201: WikiChildSectionSerializer})
    def post(self, request, pk):
        """하위 섹션 추가. 개인 위키는 주인이 취준 현황 아래에, 기업 위키는 누구나."""
        document = get_visible_document(request.user, pk)

        serializer = WikiSectionCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        section = add_subsection(request.user, document, serializer.validated_data)
        return Response(
            section_payload(request.user, document, section), status=status.HTTP_201_CREATED
        )


@extend_schema(tags=["wiki"])
class WikiSectionOrderView(APIView):
    """하위 섹션 순서 변경."""

    @extend_schema(
        request=WikiSectionOrderSerializer, responses=WikiChildSectionSerializer(many=True)
    )
    def put(self, request, pk):
        """한 상위 섹션의 하위 섹션을 보낸 순서대로 놓는다. 바뀐 하위 섹션 목록을 돌려준다."""
        document = get_visible_document(request.user, pk)

        serializer = WikiSectionOrderSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        sections = reorder_subsections(
            request.user, document, serializer.validated_data["section_ids"]
        )
        return Response([section_payload(request.user, document, item) for item in sections])


@extend_schema(tags=["wiki"])
class WikiSectionDetailView(APIView):
    """위키 섹션 편집 · 삭제."""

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

    @extend_schema(responses={200: None})
    def delete(self, request, pk, section_id):
        """사용자가 추가한 섹션을 편집 이력과 함께 지운다. 개인 위키는 주인, 기업 위키는 루트."""
        document = get_visible_document(request.user, pk)
        if section_id > MAX_BIGINT:
            raise NotFound()

        delete_subsection(request.user, document, section_id)
        # 공통 renderer가 모든 응답에 본문을 붙인다 (204 대신 200 + data null)
        return Response(None)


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


def revision_rows(document):
    """이력 목록 한 줄에 필요한 값을 붙인 버전들.

    - previous_id: 권한만 바꾼 저장은 이력이 없어 version이 건너뛸 수 있다.
      그래서 version - 1이 아니라 "더 작은 version 중 가장 큰 것"을 앞 버전으로 본다
    - is_latest: 같은 섹션에 더 큰 version이 없으면 최신 (최신 버전은 숨길 수 없다)
    """
    previous = (
        WikiRevision.objects.filter(
            section_id=OuterRef("section_id"), version__lt=OuterRef("version")
        )
        .order_by("-version")
        .values("id")[:1]
    )
    newer = WikiRevision.objects.filter(
        section_id=OuterRef("section_id"), version__gt=OuterRef("version")
    )
    return visible_revisions(document).annotate(
        previous_id=Subquery(previous), is_latest=~Exists(newer)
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

        self.document = document
        revisions = revision_rows(document)

        section_id = params.validated_data.get("section_id")
        if section_id is not None:
            revisions = revisions.filter(section_id=section_id)

        return revisions

    def get_serializer_context(self):
        """줄마다 숨기기 버튼을 보여 줄지 정하려고 숨길 권한을 한 번만 계산해 넘긴다."""
        context = super().get_serializer_context()
        document = getattr(self, "document", None)
        context["can_hide"] = document is not None and can_hide_revision(
            self.request.user, document
        )
        return context


@extend_schema(tags=["wiki"])
class WikiRevisionHideView(APIView):
    """버전 숨김."""

    @extend_schema(request=None, responses=WikiRevisionSerializer)
    def post(self, request, pk, revision_id):
        """버전 하나를 숨긴다. 숨긴 버전은 제목 · 본문 · 편집 요약이 가려진다."""
        document = get_visible_document(request.user, pk)
        if revision_id > MAX_BIGINT:
            raise NotFound()

        revision = hide_revision(request.user, document, revision_id)
        row = revision_rows(document).get(pk=revision.pk)
        context = {"can_hide": can_hide_revision(request.user, document)}
        return Response(WikiRevisionSerializer(row, context=context).data)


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
