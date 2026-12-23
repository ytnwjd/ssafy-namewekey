"""자료 공유 API.

- 목록 · 작성: GET · POST /posts/
- 상세 · 수정 · 삭제: GET · PATCH · DELETE /posts/{id}/
- 좋아요 · 취소: POST · DELETE /posts/{id}/like/
"""

from django.db import transaction
from django.db.models import BooleanField, F, Q
from django.db.models.expressions import RawSQL
from django.utils import timezone
from drf_spectacular.utils import extend_schema
from rest_framework.exceptions import NotFound, PermissionDenied
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.common.banned_words import check_banned_words
from apps.common.exceptions import BusinessError
from apps.common.pagination import PageNumberPagination
from apps.common.permissions import MAX_BIGINT, is_root
from apps.posts.models import Post, PostLike
from apps.posts.permissions import can_delete_post, can_edit_post, can_view_post, is_author
from apps.posts.serializers import (
    PostDetailSerializer,
    PostLikeResponseSerializer,
    PostListParamsSerializer,
    PostListSerializer,
    PostWriteSerializer,
)


def get_visible_post(user, pk, lock=False):
    """볼 수 있는 글. 없거나 볼 수 없으면 404 (다른 반 글이 있다는 것도 알리지 않는다).

    lock=True면 트랜잭션이 끝날 때까지 이 글 행을 잠근다 (수정 · 삭제 · 숨김이 서로 덮어쓰지 않게).
    """
    if pk > MAX_BIGINT:
        raise NotFound()

    posts = Post.objects.select_related("author", "company")
    if lock:
        # 작성자 · 기업은 비어 있을 수 있는 outer join이라 글 행만 잠근다
        posts = posts.select_for_update(of=("self",))
    post = posts.filter(pk=pk).first()
    if post is None or not can_view_post(user, post):
        raise NotFound()

    return post


def check_post_words(post):
    """제목 · 본문 · 태그에 금칙어가 있으면 400 BANNED_WORD_INCLUDED."""
    check_banned_words(post.title, post.body, *post.tags, classroom_id=post.classroom_id)


def detail_response(request, post, status=200):
    """상세 응답 (can_edit · can_delete는 요청한 사람 기준)."""
    data = PostDetailSerializer(post, context={"user": request.user}).data
    return Response(data, status=status)


@extend_schema(tags=["posts"])
class PostListCreateView(APIView):
    """자료 목록 · 작성."""

    @extend_schema(parameters=[PostListParamsSerializer], responses=PostListSerializer(many=True))
    def get(self, request):
        """같은 반 게시글 목록. status=draft면 내 임시 저장 글만 (최근 수정순)."""
        params = PostListParamsSerializer(data=request.query_params)
        params.is_valid(raise_exception=True)
        params = params.validated_data
        user = request.user

        posts = (
            Post.objects.for_list()
            .select_related("author", "company")
            .filter(deleted_at__isnull=True)
        )

        if params["status"] == Post.Status.DRAFT:
            posts = posts.filter(status=Post.Status.DRAFT, author=user).order_by("-updated_at")
        else:
            # 숨긴 글은 목록에서 빠진다 (관리자는 신고 관리 화면에서 본다)
            posts = posts.filter(status=Post.Status.PUBLISHED, is_hidden=False)
            if not is_root(user):
                posts = posts.filter(classroom_id=user.classroom_id)
            # 같은 값이면 최신 글이 위로 (페이지가 넘어가도 순서가 흔들리지 않게 id까지)
            posts = posts.order_by(params["ordering"], "-published_at", "-id")

        if params.get("category"):
            posts = posts.filter(category=params["category"])
        if params.get("tag"):
            # 태그는 저장할 때 대소문자를 무시하고 합치므로, 거를 때도 대소문자를 무시한다
            posts = posts.alias(
                has_tag=RawSQL(
                    "EXISTS (SELECT 1 FROM unnest(post.tags) AS tag WHERE lower(tag) = lower(%s))",
                    [params["tag"]],
                    output_field=BooleanField(),
                )
            ).filter(has_tag=True)
        if params.get("q"):
            q = params["q"]
            posts = posts.filter(Q(title__icontains=q) | Q(body__icontains=q))

        paginator = PageNumberPagination()
        page = paginator.paginate_queryset(posts, request, view=self)
        return paginator.get_paginated_response(PostListSerializer(page, many=True).data)

    @extend_schema(request=PostWriteSerializer, responses={201: PostDetailSerializer})
    def post(self, request):
        """글 작성. status=draft면 임시 저장 (게시 시각 없음)."""
        user = request.user
        # 루트처럼 반이 없으면 글을 올릴 곳이 없다
        if user.classroom_id is None:
            raise PermissionDenied("반이 있는 사용자만 자료를 올릴 수 있어요.")

        serializer = PostWriteSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        post = Post(author=user, classroom_id=user.classroom_id, **serializer.validated_data)
        if post.status == Post.Status.PUBLISHED:
            post.published_at = timezone.now()

        check_post_words(post)
        post.save()
        return detail_response(request, post, status=201)


@extend_schema(tags=["posts"])
class PostDetailView(APIView):
    """자료 상세 · 수정 · 삭제."""

    @extend_schema(responses=PostDetailSerializer)
    def get(self, request, pk):
        """상세. 게시된 글은 볼 때마다 조회 수가 1 오른다 (작성자 본인이 볼 때는 세지 않는다)."""
        post = get_visible_post(request.user, pk)

        # 작성자는 고치기 화면을 열 때도 이 API를 부르므로 세지 않는다
        if post.status == Post.Status.PUBLISHED and not is_author(request.user, post):
            # 동시에 여러 명이 봐도 빠지지 않게 DB에서 더한다
            Post.objects.filter(pk=post.pk).update(view_count=F("view_count") + 1)
            post.view_count += 1

        return detail_response(request, post)

    @extend_schema(request=PostWriteSerializer(partial=True), responses=PostDetailSerializer)
    def patch(self, request, pk):
        """작성자만 고친다. 보낸 필드만 바꾸고, 임시 저장 글은 status=published로 게시한다.

        글 행을 잠그고 읽은 뒤 바꾼 필드만 저장한다. 그래서 그사이 오른 조회 수나
        관리자 숨김 · 삭제를 덮어쓰지 않고, 먼저 숨겨지거나 지워졌으면 그 상태로 판단한다.
        """
        with transaction.atomic():
            post = get_visible_post(request.user, pk, lock=True)
            if not can_edit_post(request.user, post):
                raise PermissionDenied("작성자만 고칠 수 있어요.")

            serializer = PostWriteSerializer(data=request.data, partial=True)
            serializer.is_valid(raise_exception=True)
            data = serializer.validated_data

            # 게시한 글을 임시 저장으로 되돌리면 다른 사람 화면에서 갑자기 사라지므로 막는다
            new_status = data.get("status", post.status)
            if post.status == Post.Status.PUBLISHED and new_status == Post.Status.DRAFT:
                raise BusinessError(
                    "POST_ALREADY_PUBLISHED", "게시한 글은 임시 저장으로 되돌릴 수 없어요.", 400
                )

            changed = set(data)
            for field, value in data.items():
                setattr(post, field, value)
            if new_status == Post.Status.PUBLISHED and post.published_at is None:
                post.published_at = timezone.now()
                changed.add("published_at")

            check_post_words(post)
            post.save(update_fields=[*sorted(changed), "updated_at"])

        return detail_response(request, post)

    @extend_schema(responses={200: None})
    def delete(self, request, pk):
        """작성자 · 그 반 반장 · 루트가 지운다. 행은 남기고 삭제 시각만 적는다.

        수정과 같이 글 행을 잠가서, 동시에 지우면 한 번만 지워지고 뒤 요청은 404가 된다.
        """
        with transaction.atomic():
            post = get_visible_post(request.user, pk, lock=True)
            if not can_delete_post(request.user, post):
                raise PermissionDenied("작성자나 관리자만 지울 수 있어요.")

            post.deleted_at = timezone.now()
            post.save(update_fields=["deleted_at", "updated_at"])
        return Response(None)


def set_like(user, pk, liked):
    """좋아요를 누르거나(liked=True) 취소한다. 이미 그 상태면 아무것도 바꾸지 않는다.

    글 행을 잠그고 좋아요 행을 바꾼 뒤, 개수를 실제 행 수로 다시 센다. 그래서 여러 명이
    동시에 누르거나 한 사람이 연타해도 like_count가 좋아요 행 수와 어긋나지 않고,
    그사이 글이 숨겨지거나 지워졌으면 그 상태로 판단한다 (404).
    """
    with transaction.atomic():
        post = get_visible_post(user, pk, lock=True)
        # 임시 저장 · 숨김 글은 작성자 · 관리자에게 보여도 좋아요는 못 누른다
        if post.status != Post.Status.PUBLISHED or post.is_hidden:
            raise NotFound()

        likes = PostLike.objects.filter(post=post, user=user)
        if liked and not likes.exists():
            PostLike.objects.create(post=post, user=user)
        elif not liked:
            likes.delete()

        like_count = post.likes.count()
        if like_count != post.like_count:
            Post.objects.filter(pk=post.pk).update(like_count=like_count)

    return Response({"liked": liked, "like_count": like_count})


@extend_schema(tags=["posts"])
class PostLikeView(APIView):
    """자료 좋아요 누르기 · 취소. 게시된 글만 (임시 저장 · 숨김 · 삭제 글은 404)."""

    @extend_schema(request=None, responses=PostLikeResponseSerializer)
    def post(self, request, pk):
        """좋아요를 누른다. 이미 눌렀으면 그대로."""
        return set_like(request.user, pk, liked=True)

    @extend_schema(responses=PostLikeResponseSerializer)
    def delete(self, request, pk):
        """좋아요를 취소한다. 누른 적 없으면 그대로."""
        return set_like(request.user, pk, liked=False)
