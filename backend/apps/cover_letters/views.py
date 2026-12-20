"""AI 자소서 API.

- 재료: GET /cover-letters/materials/?company_id=
  내 위키 섹션 · 보유 기술 · 희망 직군 · 기업 위키 섹션 · 이 기업의 내 스크랩 공고, 오늘 남은 횟수
- 초안 생성: POST /cover-letters/drafts/
  지원 직무(직무명 필수, 업무 설명 선택)와 고른 재료로 문항마다 답변을 쓰고
  바로 저장한다. 1인 하루 COVER_LETTER_DAILY_LIMIT번 (실패는 안 셈)
- 초안 목록: GET /cover-letters/drafts/?company_id= (본인 초안, 최근 수정순 + 기업별 개수)
- 초안 상세 · 저장 · 삭제: GET · PATCH · DELETE /cover-letters/drafts/{id}/
  본인 초안만. 남의 초안은 404. 저장은 제목과 문항별 소제목 · 답변만 고친다
"""

from django.db import transaction
from django.db.models import Count, Prefetch
from django.utils import timezone
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework.exceptions import NotFound
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.common.exceptions import BusinessError
from apps.common.permissions import MAX_BIGINT
from apps.cover_letters import materials as m
from apps.cover_letters import prompts
from apps.cover_letters.models import CoverLetterDraft, CoverLetterQuestion
from apps.cover_letters.serializers import (
    DraftCreateSerializer,
    DraftListParamsSerializer,
    DraftSerializer,
    DraftSummarySerializer,
    DraftUpdateSerializer,
    MaterialsParamsSerializer,
)
from apps.jobs.models import JobPosting
from apps.llm import client, usage
from apps.llm.models import LlmUsageLog

COVER_LETTER_DAILY_LIMIT = 10
FEATURE = LlmUsageLog.Feature.COVER_LETTER


def section_item(section, default_selected):
    """재료 목록의 섹션 하나."""
    return {
        "id": section.id,
        "heading": section.heading,
        "parent_id": section.parent_id,
        "template_key": section.template_key,
        "is_empty": not section.body.strip(),
        "default_selected": default_selected,
    }


def usage_payload(user):
    return {"used": usage.used_today(user, FEATURE), "limit": COVER_LETTER_DAILY_LIMIT}


class MaterialsView(APIView):
    """AI 자소서 재료."""

    @extend_schema(
        parameters=[OpenApiParameter("company_id", int, required=True)],
        responses={200: OpenApiTypes.OBJECT},
        summary="AI 자소서 재료",
    )
    def get(self, request):
        params = MaterialsParamsSerializer(data=request.query_params)
        params.is_valid(raise_exception=True)
        user = request.user
        company = m.visible_company(user, params.validated_data["company_id"])

        postings = m.scrapped_postings(user, company)
        skills_by_posting = m.posting_skills(postings)
        return Response(
            {
                "company": {"id": company.id, "name": company.name},
                "usage": usage_payload(user),
                "wiki_sections": [section_item(s, d) for s, d in m.my_wiki_sections(user)],
                "skills": [
                    {"slug": s.skill.slug, "name": s.skill.name, "level": s.level}
                    for s in m.my_skills(user)
                ],
                # 지원 직무 칸을 미리 채울 때 쓴다 (1지망부터)
                "desired_roles": m.desired_role_names(user),
                "company_wiki_sections": [
                    section_item(s, d) for s, d in m.company_wiki_sections(company)
                ],
                "job_postings": [
                    {
                        "id": posting.id,
                        "title": posting.title,
                        "deadline_at": posting.deadline_at,
                        "is_always_open": posting.is_always_open,
                        "skills": [
                            {"slug": skill.slug, "name": skill.name}
                            for skill in skills_by_posting[posting.id]
                        ],
                    }
                    for posting in postings
                ],
            }
        )


def pick(items, wanted, key, field):
    """wanted 순서대로 items에서 고른다. 고를 수 없는 값이 있으면 400."""
    by_key = {key(item): item for item in items}
    missing = [value for value in wanted if value not in by_key]
    if missing:
        raise BusinessError(
            "VALIDATION_ERROR",
            "고를 수 없는 재료가 있어요. 화면을 새로 고친 뒤 다시 골라 주세요.",
            400,
            {"materials": {field: ["고를 수 없는 재료가 있어요."]}},
        )
    return [by_key[value] for value in wanted]


def in_page_order(picked, ordered):
    """고른 섹션을 위키 화면 순서로."""
    ids = {section.id for section in picked}
    return [section for section in ordered if section.id in ids]


class DraftListView(APIView):
    """AI 자소서 초안 목록 · 생성."""

    @extend_schema(
        parameters=[OpenApiParameter("company_id", int, required=False)],
        responses={200: OpenApiTypes.OBJECT},
        summary="내 자소서 초안 목록",
        operation_id="cover_letters_drafts_list",
    )
    def get(self, request):
        params = DraftListParamsSerializer(data=request.query_params)
        params.is_valid(raise_exception=True)
        mine = CoverLetterDraft.objects.filter(user=request.user)

        drafts = (
            mine.select_related("company", "job_posting")
            .prefetch_related(
                Prefetch(
                    "questions",
                    queryset=CoverLetterQuestion.objects.only(
                        "id", "draft_id", "sort_order", "answer"
                    ),
                )
            )
            .order_by("-updated_at", "-id")
        )
        company_id = params.validated_data.get("company_id")
        if company_id:
            drafts = drafts.filter(company_id=company_id)

        # 기업 필터 칩: 필터와 상관없이 내 초안 전체 기준
        counts = (
            mine.values("company_id", "company__name")
            .annotate(count=Count("id"))
            .order_by("company__name", "company_id")
        )
        return Response(
            {
                "items": DraftSummarySerializer(drafts, many=True).data,
                "company_counts": [
                    {
                        "company_id": row["company_id"],
                        "name": row["company__name"],
                        "count": row["count"],
                    }
                    for row in counts
                ],
            }
        )

    @extend_schema(
        request=DraftCreateSerializer,
        responses={201: DraftSerializer},
        summary="AI 자소서 초안 생성",
    )
    def post(self, request):
        serializer = DraftCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        chosen = data["materials"]
        questions = data["questions"]
        user = request.user

        company = m.visible_company(user, data["company_id"])

        # 재료 확인 (본인 위키 · 내 기술 · 이 기업 위키 · 내가 스크랩한 이 기업 공고만)
        my_sections = [section for section, _ in m.my_wiki_sections(user)]
        wiki_sections = in_page_order(
            pick(my_sections, chosen["wiki_section_ids"], lambda s: s.id, "wiki_section_ids"),
            my_sections,
        )
        skills = pick(
            m.my_skills(user), chosen["skill_slugs"], lambda s: s.skill.slug, "skill_slugs"
        )
        company_sections_all = [section for section, _ in m.company_wiki_sections(company)]
        company_sections = in_page_order(
            pick(
                company_sections_all,
                chosen["company_wiki_section_ids"],
                lambda s: s.id,
                "company_wiki_section_ids",
            ),
            company_sections_all,
        )
        posting = None
        if data.get("job_posting_id"):
            posting = JobPosting.objects.filter(
                pk=data["job_posting_id"], company=company, scraps__user=user
            ).first()
            if posting is None:
                raise BusinessError(
                    "VALIDATION_ERROR",
                    "고를 수 없는 공고예요. 이 기업 공고를 스크랩한 뒤 골라 주세요.",
                    400,
                    {"job_posting_id": ["고를 수 없는 공고예요."]},
                )
        posting_skill_names = []
        if posting is not None and chosen["posting_skills"]:
            posting_skill_names = [s.name for s in m.posting_skills([posting])[posting.id]]

        # 내용이 없는 섹션은 보내지 않는다
        wiki_sections = [s for s in wiki_sections if s.body.strip()]
        company_sections = [s for s in company_sections if s.body.strip()]
        if not wiki_sections and not skills:
            raise BusinessError(
                "MATERIALS_REQUIRED",
                "내용이 있는 내 위키 섹션이나 보유 기술을 하나 이상 골라 주세요.",
                400,
            )

        parents = {s.id: s for s in my_sections}
        company_parents = {s.id: s for s in company_sections_all}

        log = usage.reserve(user, FEATURE, client.chat_model(), COVER_LETTER_DAILY_LIMIT)
        if log is None:
            raise BusinessError(
                "COVER_LETTER_LIMIT",
                f"AI 자소서는 하루 {COVER_LETTER_DAILY_LIMIT}번까지 쓸 수 있어요. "
                "내일 다시 시도해 주세요.",
                429,
            )

        messages = prompts.build_messages(
            company=company,
            posting=posting,
            posting_skill_names=posting_skill_names,
            wiki_sections=wiki_sections,
            parents=parents,
            company_sections=company_sections,
            company_parents=company_parents,
            skills=skills,
            questions=questions,
            job_title=data["job_title"],
            job_description=data["job_description"],
            desired_roles=m.desired_role_names(user),
        )
        try:
            result = client.chat_json(messages, max_tokens=prompts.max_tokens_for(questions))
        except client.LlmError as error:
            usage.finish(
                log, error.status, latency_ms=error.latency_ms, error_code=error.error_code
            )
            raise_unavailable()

        answers = prompts.parse_answers(result.content, len(questions))
        if answers is None:
            usage.finish(
                log,
                LlmUsageLog.Status.FAILED,
                model=result.model,
                prompt_tokens=result.prompt_tokens,
                completion_tokens=result.completion_tokens,
                latency_ms=result.latency_ms,
                error_code="LLM_BAD_RESPONSE",
            )
            raise_unavailable()

        skill_names = {s.skill.slug: s.skill.name for s in skills}
        now = timezone.now()
        try:
            with transaction.atomic():
                draft = CoverLetterDraft.objects.create(
                    user=user,
                    company=company,
                    job_posting=posting,
                    title=default_title(company, posting),
                    materials={
                        "wiki_section_ids": chosen["wiki_section_ids"],
                        "skill_slugs": chosen["skill_slugs"],
                        "company_wiki_section_ids": chosen["company_wiki_section_ids"],
                        "posting_skills": chosen["posting_skills"],
                        "job_title": data["job_title"],
                        "job_description": data["job_description"],
                    },
                )
                CoverLetterQuestion.objects.bulk_create(
                    CoverLetterQuestion(
                        draft=draft,
                        sort_order=index,
                        question=item["question"],
                        char_limit=item["char_limit"],
                        title=prompts.finish_title(parsed["title"], skill_names),
                        answer=prompts.finish_answer(
                            parsed["answer"], item["char_limit"], skill_names
                        ),
                        evidence=prompts.evidence_from_tags(
                            parsed["tags"],
                            wiki_sections=wiki_sections,
                            company_sections=company_sections,
                            skills=skills,
                            posting=posting,
                            parents=parents,
                            company_parents=company_parents,
                            job_title=data["job_title"],
                        ),
                        tips=[prompts.strip_tags(tip, skill_names) for tip in parsed["tips"]],
                        generated_at=now,
                    )
                    for index, (item, parsed) in enumerate(zip(questions, answers, strict=True))
                )
                usage.finish(
                    log,
                    LlmUsageLog.Status.SUCCESS,
                    model=result.model,
                    prompt_tokens=result.prompt_tokens,
                    completion_tokens=result.completion_tokens,
                    latency_ms=result.latency_ms,
                )
        except Exception:
            # 저장에 실패하면 pending으로 남아 한도를 잡아먹지 않게 실패로 바꾼다
            usage.finish(
                log,
                LlmUsageLog.Status.FAILED,
                model=result.model,
                latency_ms=result.latency_ms,
                error_code="SAVE_FAILED",
            )
            raise

        return Response(DraftSerializer(draft).data, status=201)


def my_draft(user, pk, *, lock=False):
    """본인 초안. 없거나 남의 초안이면 404."""
    if pk > MAX_BIGINT:
        raise NotFound()
    drafts = CoverLetterDraft.objects.select_related("company", "job_posting")
    if lock:
        drafts = drafts.select_for_update(of=("self",))
    draft = drafts.filter(pk=pk, user=user).first()
    if draft is None:
        raise NotFound()
    return draft


class DraftDetailView(APIView):
    """AI 자소서 초안 상세 · 저장 · 삭제. 본인 초안만."""

    @extend_schema(responses={200: DraftSerializer}, summary="자소서 초안 상세")
    def get(self, request, pk):
        return Response(DraftSerializer(my_draft(request.user, pk)).data)

    @extend_schema(
        request=DraftUpdateSerializer,
        responses={200: DraftSerializer},
        summary="자소서 초안 저장",
    )
    def patch(self, request, pk):
        """제목과 문항별 소제목 · 답변을 고친다. 바뀐 문항은 is_edited = true."""
        serializer = DraftUpdateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        with transaction.atomic():
            draft = my_draft(request.user, pk, lock=True)
            by_id = {question.id: question for question in draft.questions.all()}
            changes = data.get("questions", [])
            unknown = [item["id"] for item in changes if item["id"] not in by_id]
            if unknown:
                raise BusinessError(
                    "VALIDATION_ERROR",
                    "이 초안에 없는 문항이 있어요. 화면을 새로 고친 뒤 다시 저장해 주세요.",
                    400,
                    {"questions": ["이 초안에 없는 문항이 있어요."]},
                )

            for item in changes:
                question = by_id[item["id"]]
                fields = [
                    field
                    for field in ("title", "answer")
                    # 앞뒤 공백만 다른 값은 고친 것으로 보지 않는다
                    if field in item and item[field] != getattr(question, field).strip()
                ]
                if not fields:
                    continue
                for field in fields:
                    setattr(question, field, item[field])
                question.is_edited = True
                question.save(update_fields=[*fields, "is_edited", "updated_at"])

            if "title" in data:
                draft.title = data["title"]
            # 문항만 고쳐도 목록의 최근 수정순에 반영되게 초안도 저장한다
            draft.save(update_fields=["title", "updated_at"])

        return Response(DraftSerializer(draft).data)

    @extend_schema(responses={200: None}, summary="자소서 초안 삭제")
    def delete(self, request, pk):
        with transaction.atomic():
            my_draft(request.user, pk, lock=True).delete()
        # 공통 renderer가 모든 응답에 본문을 붙인다 (204 대신 200 + data null)
        return Response(None)


def raise_unavailable():
    raise BusinessError(
        "LLM_UNAVAILABLE",
        "AI가 지금 답하지 못했어요. 잠시 후 다시 시도해 주세요. (횟수는 차감되지 않아요)",
        502,
    )


def default_title(company, posting):
    """기본 제목: 기업 + 공고 제목 (없으면 '기업 자소서')."""
    title = f"{company.name} {posting.title}" if posting else f"{company.name} 자소서"
    return title[:100]
