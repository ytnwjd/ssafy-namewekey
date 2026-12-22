"""AI 준비 플랜 API.

- 오늘 사용량: GET /jobs/prep-plan/usage/
- 플랜 만들기: POST /jobs/{id}/prep-plan/ (저장하지 않음). 1인 하루 prep_plan.DAILY_LIMIT번,
  실패한 호출은 세지 않는다. 부족 기술이 없으면 LLM을 부르지 않고 400
- 내 위키에 추가: POST /jobs/{id}/prep-plan/wiki/ {steps}
  내 개인 위키 '취준 현황' 아래 하위 섹션으로 저장한다. 매칭률은 서버가 다시 계산한다
"""

from django.shortcuts import get_object_or_404
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema
from rest_framework import serializers
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.common.exceptions import BusinessError
from apps.jobs import prep_plan as plan
from apps.jobs.selectors import get_job_postings
from apps.llm import client, usage
from apps.llm.models import LlmUsageLog
from apps.wiki.models import WikiDocument, WikiSection
from apps.wiki.services import add_subsection

FEATURE = LlmUsageLog.Feature.PREP_PLAN


class PrepPlanStepSerializer(serializers.Serializer):
    skill = serializers.CharField(max_length=50)
    tasks = serializers.CharField(max_length=plan.TASKS_CHARS)
    weeks = serializers.IntegerField(min_value=1, max_value=plan.WEEKS_MAX)


class PrepPlanWikiSerializer(serializers.Serializer):
    steps = PrepPlanStepSerializer(many=True, min_length=1, max_length=plan.STEPS_MAX)


def usage_payload(user):
    return {"used": usage.used_today(user, FEATURE), "limit": plan.DAILY_LIMIT}


def unavailable():
    return BusinessError(
        "LLM_UNAVAILABLE",
        "AI가 지금 답하지 못했어요. 잠시 후 다시 시도해 주세요. (횟수는 차감되지 않아요)",
        502,
    )


def visible_posting(user, pk):
    return get_object_or_404(get_job_postings(user, active_only=False), pk=pk)


def posting_brief(posting):
    return {"id": posting.id, "title": posting.title, "company": posting.company_name_raw}


def ask(user, messages, missing):
    """한도를 잡고 LLM을 부른 뒤 응답을 정리한다. 실패하면 한도를 돌려준다."""
    log = usage.reserve(user, FEATURE, client.chat_model(), plan.DAILY_LIMIT)
    if log is None:
        raise BusinessError(
            "PREP_PLAN_LIMIT",
            f"AI 준비 플랜은 하루 {plan.DAILY_LIMIT}번까지 만들 수 있어요. "
            "내일 다시 시도해 주세요.",
            429,
        )
    try:
        result = client.chat_json(messages, max_tokens=plan.MAX_TOKENS)
    except client.LlmError as error:
        usage.finish(log, error.status, latency_ms=error.latency_ms, error_code=error.error_code)
        raise unavailable() from None

    parsed = plan.parse_plan(result.content, missing)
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


@extend_schema(tags=["jobs"])
class PrepPlanUsageView(APIView):
    """AI 준비 플랜 오늘 사용량."""

    @extend_schema(responses={200: OpenApiTypes.OBJECT}, summary="AI 준비 플랜 오늘 사용량")
    def get(self, request):
        return Response(usage_payload(request.user))


@extend_schema(tags=["jobs"])
class PrepPlanView(APIView):
    """공고 하나의 부족 기술로 학습 순서를 만든다 (저장하지 않음)."""

    @extend_schema(request=None, responses={200: OpenApiTypes.OBJECT}, summary="AI 준비 플랜")
    def post(self, request, pk):
        user = request.user
        posting = visible_posting(user, pk)
        skills = plan.posting_skills(posting)
        levels, desired = plan.skill_levels(user), plan.desired_roles(user)
        current = plan.current_match(posting, skills, levels, desired)
        missing = current["missing_skill_slugs"]
        if not missing:
            raise BusinessError(
                "PREP_PLAN_NOTHING_MISSING",
                "이 공고에 필요한 기술을 이미 모두 갖고 있어요.",
                400,
            )

        parsed = ask(user, plan.build_messages(posting, skills, levels, missing), missing)
        names = {slug: name for slug, name, _ in skills}
        required = {slug for slug, _, is_required in skills if is_required}
        planned = [step["skill"] for step in parsed["steps"]]
        return Response(
            {
                "job": posting_brief(posting),
                "steps": [
                    {
                        "skill": {
                            "slug": step["skill"],
                            "name": names[step["skill"]],
                            "required": step["skill"] in required,
                        },
                        "tasks": step["tasks"],
                        "weeks": step["weeks"],
                    }
                    for step in parsed["steps"]
                ],
                "comment": parsed["comment"],
                "score": {
                    "current": current["score"],
                    "expected": plan.expected_score(posting, skills, levels, desired, planned),
                },
                "usage": usage_payload(user),
            }
        )


@extend_schema(tags=["jobs"])
class PrepPlanWikiView(APIView):
    """만든 플랜을 내 개인 위키 '취준 현황' 아래 하위 섹션으로 추가한다."""

    @extend_schema(
        request=PrepPlanWikiSerializer,
        responses={201: OpenApiTypes.OBJECT},
        summary="AI 준비 플랜 내 위키에 추가",
    )
    def post(self, request, pk):
        user = request.user
        posting = visible_posting(user, pk)
        serializer = PrepPlanWikiSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        steps = serializer.validated_data["steps"]

        skills = plan.posting_skills(posting)
        names = {slug: name for slug, name, _ in skills}
        planned = [step["skill"] for step in steps]
        if any(slug not in names for slug in planned) or len(set(planned)) != len(planned):
            raise BusinessError(
                "PREP_PLAN_INVALID", "이 공고에 없는 기술이 플랜에 들어 있어요.", 400
            )

        document = WikiDocument.objects.filter(
            owner=user, doc_type=WikiDocument.DocType.PERSONAL, deleted_at__isnull=True
        ).first()
        parent = (
            document
            and document.sections.filter(
                template_key=WikiSection.TemplateKey.JOB_STATUS, parent__isnull=True
            ).first()
        )
        if parent is None:
            raise BusinessError(
                "PREP_PLAN_NO_WIKI", "내 위키의 취준 현황 섹션을 찾지 못했어요.", 400
            )

        levels, desired = plan.skill_levels(user), plan.desired_roles(user)
        score = plan.current_match(posting, skills, levels, desired)["score"]
        expected = plan.expected_score(posting, skills, levels, desired, planned)
        section = add_subsection(
            user,
            document,
            {
                "parent_id": parent.id,
                "heading": plan.wiki_heading(posting),
                "body": plan.wiki_body(steps, names, score, expected),
                "summary": "AI 준비 플랜 추가",
            },
        )
        return Response({"document_id": document.id, "section_id": section.id}, status=201)
