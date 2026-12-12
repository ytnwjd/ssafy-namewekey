"""메인 화면 API."""

from datetime import timedelta

from django.db.models import Q
from django.utils import timezone
from drf_spectacular.utils import extend_schema
from rest_framework import generics
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.models import User
from apps.main.models import Notice
from apps.main.serializers import CommunitySerializer, NoticeSerializer
from apps.posts.models import Post
from apps.wiki.models import WikiDocument, WikiRevision
from apps.wiki.services import CREATED_SUMMARY
from apps.wiki.views import member_documents

# 위젯마다 보여 줄 개수
RECENT_POST_LIMIT = 5
RECENT_WIKI_EDIT_LIMIT = 5
CLASSMATE_LIMIT = 50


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


def visible_class_documents(user):
    """우리 반 개인 위키 중 내가 볼 수 있는 것 (숨긴 위키는 주인만, 탈퇴 · 승인 전은 제외)."""
    return WikiDocument.objects.filter(
        Q(is_hidden=False) | Q(owner=user),
        classroom_id=user.classroom_id,
        doc_type=WikiDocument.DocType.PERSONAL,
        deleted_at__isnull=True,
        owner__is_active=True,
        owner__status=User.Status.APPROVED,
    )


def recent_wiki_edits(user, documents):
    """우리 반 최근 위키 편집. 숨긴 버전과 위키를 처음 만들 때 생긴 기본 섹션은 뺀다."""
    revisions = (
        WikiRevision.objects.filter(document__in=documents, is_hidden=False)
        .exclude(summary=CREATED_SUMMARY)
        .select_related("document", "editor")
        .order_by("-created_at", "-id")[:RECENT_WIKI_EDIT_LIMIT]
    )
    return [
        {
            "id": revision.pk,
            "document": {"id": revision.document_id, "title": revision.document.title},
            "section_id": revision.section_id,
            "heading": revision.heading,
            "summary": revision.summary,
            "editor": (
                {"id": revision.editor_id, "name": revision.editor.name}
                if revision.editor_id
                else None
            ),
            "created_at": revision.created_at,
        }
        for revision in revisions
    ]


@extend_schema(tags=["main"])
class CommunityView(APIView):
    """메인 커뮤니티 위젯을 한 번에 돌려준다.

    - briefing: 최근 7일 새 자료 수 · 오늘 위키 편집 수 · 우리 반 구성원 수
    - recent_posts: 최근 게시된 자료 5개 (숨긴 글 제외)
    - recent_wiki_edits: 최근 위키 편집 5개
    - classmates: 우리 반 개인 위키 카드 (최근 편집순, 최대 50명)
    반이 없는 루트는 모두 비어 있다.
    """

    @extend_schema(responses=CommunitySerializer)
    def get(self, request):
        """우리 반 기준 커뮤니티 위젯 데이터."""
        user = request.user
        if user.classroom_id is None:
            empty = {"new_post_count": 0, "wiki_edit_count": 0, "classmate_count": 0}
            data = {
                "briefing": empty,
                "recent_posts": [],
                "recent_wiki_edits": [],
                "classmates": [],
            }
            return Response(CommunitySerializer(data).data)

        now = timezone.now()
        today_start = timezone.localtime(now).replace(hour=0, minute=0, second=0, microsecond=0)

        posts = Post.objects.filter(
            classroom_id=user.classroom_id,
            status=Post.Status.PUBLISHED,
            is_hidden=False,
            deleted_at__isnull=True,
        )
        documents = visible_class_documents(user)
        classmates = (
            member_documents().filter(pk__in=documents.values("pk")).order_by("-updated_at", "-id")
        )

        data = {
            "briefing": {
                "new_post_count": posts.filter(published_at__gte=now - timedelta(days=7)).count(),
                "wiki_edit_count": WikiRevision.objects.filter(
                    document__in=documents, is_hidden=False, created_at__gte=today_start
                )
                .exclude(summary=CREATED_SUMMARY)
                .count(),
                "classmate_count": documents.count(),
            },
            "recent_posts": posts.select_related("author", "company").order_by(
                "-published_at", "-id"
            )[:RECENT_POST_LIMIT],
            "recent_wiki_edits": recent_wiki_edits(user, documents),
            "classmates": classmates[:CLASSMATE_LIMIT],
        }
        return Response(CommunitySerializer(data).data)
