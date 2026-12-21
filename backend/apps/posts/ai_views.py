"""자료 공유 AI API.

- 오늘 사용량: GET /posts/ai/usage/
- AI 초안: POST /posts/ai/draft/ (메모 → 제목 · 본문 · 태그, 저장하지 않음). 1인 하루 10번
- 태그 추천: POST /posts/ai/tags/ (제목 · 본문 → 태그 3~5개). 1인 하루 10번
실패한 호출은 횟수에 세지 않는다. 프롬프트 · 응답 본문은 남기지 않는다 (llm_usage_log는 숫자만).
"""

from drf_spectacular.utils import extend_schema
from rest_framework.exceptions import PermissionDenied
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.common.exceptions import BusinessError
from apps.llm import client, usage
from apps.llm.models import LlmUsageLog
from apps.posts import ai
from apps.posts.serializers import (
    BODY_MAX,
    PostAiDraftRequestSerializer,
    PostAiDraftResponseSerializer,
    PostAiTagsRequestSerializer,
    PostAiTagsResponseSerializer,
    PostAiUsageResponseSerializer,
)

DRAFT_DAILY_LIMIT = 10
TAGS_DAILY_LIMIT = 10
LIMITS = {
    LlmUsageLog.Feature.POST_DRAFT: DRAFT_DAILY_LIMIT,
    LlmUsageLog.Feature.POST_TAGS: TAGS_DAILY_LIMIT,
}
LABELS = {
    LlmUsageLog.Feature.POST_DRAFT: "AI 초안",
    LlmUsageLog.Feature.POST_TAGS: "태그 추천",
}


def usage_of(user, feature):
    return {"used": usage.used_today(user, feature), "limit": LIMITS[feature]}


def require_class(user):
    """반이 없으면(루트) 자료를 올릴 곳이 없어 AI도 쓰지 않는다."""
    if user.classroom_id is None:
        raise PermissionDenied("반이 있는 사용자만 자료를 올릴 수 있어요.")


def unavailable():
    return BusinessError(
        "LLM_UNAVAILABLE",
        "AI가 지금 답하지 못했어요. 잠시 후 다시 시도해 주세요. (횟수는 차감되지 않아요)",
        502,
    )


def ask(user, feature, messages, max_tokens, parse):
    """한도를 잡고 LLM을 부른 뒤 parse(content)로 정리한다. 실패하면 한도를 돌려준다."""
    limit = LIMITS[feature]
    log = usage.reserve(user, feature, client.chat_model(), limit)
    if log is None:
        raise BusinessError(
            "POST_AI_LIMIT",
            f"{LABELS[feature]}은 하루 {limit}번까지 쓸 수 있어요. 내일 다시 시도해 주세요.",
            429,
        )

    try:
        result = client.chat_json(messages, max_tokens=max_tokens)
    except client.LlmError as error:
        usage.finish(log, error.status, latency_ms=error.latency_ms, error_code=error.error_code)
        raise unavailable() from None

    parsed = parse(result.content)
    numbers = {
        "model": result.model,
        "prompt_tokens": result.prompt_tokens,
        "completion_tokens": result.completion_tokens,
        "latency_ms": result.latency_ms,
    }
    if parsed is None:
        usage.finish(log, LlmUsageLog.Status.FAILED, error_code="LLM_BAD_RESPONSE", **numbers)
        raise unavailable()

    usage.finish(log, LlmUsageLog.Status.SUCCESS, **numbers)
    return parsed


@extend_schema(tags=["posts"])
class PostAiUsageView(APIView):
    """AI 초안 · 태그 추천의 오늘 사용량."""

    @extend_schema(responses=PostAiUsageResponseSerializer, summary="자료 AI 오늘 사용량")
    def get(self, request):
        user = request.user
        return Response(
            {
                "draft": usage_of(user, LlmUsageLog.Feature.POST_DRAFT),
                "tags": usage_of(user, LlmUsageLog.Feature.POST_TAGS),
            }
        )


@extend_schema(tags=["posts"])
class PostAiDraftView(APIView):
    """메모로 자료 글 초안 만들기 (저장하지 않음)."""

    @extend_schema(
        request=PostAiDraftRequestSerializer,
        responses=PostAiDraftResponseSerializer,
        summary="자료 AI 초안",
    )
    def post(self, request):
        user = request.user
        require_class(user)
        serializer = PostAiDraftRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        feature = LlmUsageLog.Feature.POST_DRAFT
        messages = ai.draft_messages(
            data["category"], data["memo"], ai.known_tags(user.classroom_id)
        )
        draft = ask(
            user,
            feature,
            messages,
            ai.DRAFT_MAX_TOKENS,
            lambda content: ai.parse_draft(content, BODY_MAX),
        )
        return Response({**draft, "usage": usage_of(user, feature)})


@extend_schema(tags=["posts"])
class PostAiTagsView(APIView):
    """쓰고 있는 글의 태그 추천."""

    @extend_schema(
        request=PostAiTagsRequestSerializer,
        responses=PostAiTagsResponseSerializer,
        summary="자료 태그 추천",
    )
    def post(self, request):
        user = request.user
        require_class(user)
        serializer = PostAiTagsRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        feature = LlmUsageLog.Feature.POST_TAGS
        messages = ai.tags_messages(data["title"], data["body"], ai.known_tags(user.classroom_id))

        def parse(content):
            tags = ai.parse_tags(content.get("tags"))
            return tags or None

        tags = ask(user, feature, messages, ai.TAGS_MAX_TOKENS, parse)
        return Response({"tags": tags, "usage": usage_of(user, feature)})
