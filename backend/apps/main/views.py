"""메인 화면 API."""

from datetime import timedelta

from django.db.models import Q
from django.utils import timezone
from drf_spectacular.utils import extend_schema
from rest_framework import generics
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.masking import display_title, is_masked, mask_name
from apps.accounts.models import User
from apps.main.models import Notice
from apps.main.serializers import CommunitySerializer, NoticeSerializer
from apps.posts.models import Post
from apps.wiki.models import WikiDocument, WikiRevision
from apps.wiki.services import CREATED_SUMMARY
from apps.wiki.views import member_documents, mine_first_by_name

# 위젯마다 보여 줄 개수
RECENT_POST_LIMIT = 5
RECENT_WIKI_EDIT_LIMIT = 5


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


def visible_wiki_edits(documents):
    """메인에 보여 주고 세는 위키 편집. 문서에서 안 보이는 것은 뺀다.

    - 숨긴 버전
    - 숨긴 섹션과 숨긴 상위 섹션 아래 하위 섹션의 편집 (문서 · 이력 화면과 같은 기준)
    - 위키를 처음 만들 때 생긴 기본 섹션
    """
    return (
        WikiRevision.objects.filter(document__in=documents, is_hidden=False)
        .exclude(section__is_hidden=True)
        .exclude(section__parent__is_hidden=True)
        .exclude(summary=CREATED_SUMMARY)
    )


def editor_name(editor):
    """고친 사람 이름. 시연 마스킹이면 미동의 사용자를 가린다."""
    return mask_name(editor.name) if is_masked(editor) else editor.name


def recent_wiki_edits(user, documents):
    """우리 반 최근 위키 편집 (visible_wiki_edits 기준)."""
    revisions = (
        visible_wiki_edits(documents)
        # 시연 마스킹 때 개인 위키 제목(주인 이름)을 가리려고 주인도 같이 읽는다
        .select_related("document__owner", "editor")
        .order_by("-created_at", "-id")[:RECENT_WIKI_EDIT_LIMIT]
    )
    return [
        {
            "id": revision.pk,
            "document": {"id": revision.document_id, "title": display_title(revision.document)},
            "section_id": revision.section_id,
            "heading": revision.heading,
            "summary": revision.summary,
            # 섹션 첫 버전이면 '추가', 아니면 '수정'
            "is_new": revision.version == 1,
            # 개인 위키 주인이 자기 위키를 고쳤는지 (기업 위키는 주인이 없어 False)
            "by_owner": revision.editor_id is not None
            and revision.editor_id == revision.document.owner_id,
            "editor": (
                {"id": revision.editor_id, "name": editor_name(revision.editor)}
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
    - classmates: 우리 반 개인 위키 카드 (내 위키가 맨 앞, 나머지는 가나다순, 반 전체).
      화면이 직군으로 거르므로 자르지 않는다 (자르면 잘린 뒤의 친구가 필터에서 빠진다).
      한 반 인원이라 크기가 정해져 있다.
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
        classmates = mine_first_by_name(
            member_documents().filter(pk__in=documents.values("pk")), user
        )

        data = {
            "briefing": {
                "new_post_count": posts.filter(published_at__gte=now - timedelta(days=7)).count(),
                "wiki_edit_count": visible_wiki_edits(documents)
                .filter(created_at__gte=today_start)
                .count(),
                "classmate_count": documents.count(),
            },
            "recent_posts": posts.for_list()
            .select_related("author", "company")
            .order_by("-published_at", "-id")[:RECENT_POST_LIMIT],
            "recent_wiki_edits": recent_wiki_edits(user, documents),
            "classmates": classmates,
        }
        return Response(CommunitySerializer(data).data)
