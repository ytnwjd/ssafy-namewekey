"""위키 API 뷰."""

from django.db.models import F, Prefetch
from drf_spectacular.utils import extend_schema
from rest_framework.exceptions import NotFound
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.common.permissions import MAX_BIGINT
from apps.profiles.models import UserDesiredRole, UserSkill
from apps.wiki.models import WikiDocument, WikiRevision
from apps.wiki.permissions import can_view_document
from apps.wiki.serializers import WikiDocumentSerializer


@extend_schema(tags=["wiki"])
class WikiDocumentDetailView(APIView):
    """위키 문서 조회. 볼 때마다 조회 수가 1 오른다."""

    @extend_schema(responses=WikiDocumentSerializer)
    def get(self, request, pk):
        """프로필 헤더(개인) · 기업 정보(기업)와 섹션 목록을 돌려준다."""
        if pk > MAX_BIGINT:
            raise NotFound()

        document = (
            WikiDocument.objects.select_related("owner", "company")
            .prefetch_related(
                Prefetch(
                    "owner__desired_roles",
                    queryset=UserDesiredRole.objects.select_related("job_role"),
                ),
                Prefetch("owner__user_skills", queryset=UserSkill.objects.select_related("skill")),
            )
            .filter(pk=pk)
            .first()
        )
        if document is None or not can_view_document(request.user, document):
            raise NotFound()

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
