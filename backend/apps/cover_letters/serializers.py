"""AI 자소서 입력 · 출력."""

from rest_framework import serializers

from apps.common.permissions import MAX_BIGINT
from apps.cover_letters import prompts
from apps.cover_letters.models import CoverLetterDraft, CoverLetterQuestion

MAX_QUESTIONS = 5
MAX_QUESTION_CHARS = 1000
MIN_CHAR_LIMIT = 100
MAX_CHAR_LIMIT = 3000
MAX_MATERIAL_IDS = 100
MAX_JOB_TITLE_CHARS = 50
MAX_JOB_DESCRIPTION_CHARS = 2000


class MaterialsParamsSerializer(serializers.Serializer):
    """재료 조회 쿼리."""

    company_id = serializers.IntegerField(min_value=1, max_value=MAX_BIGINT)


class QuestionInputSerializer(serializers.Serializer):
    """문항 하나."""

    question = serializers.CharField(max_length=MAX_QUESTION_CHARS)
    char_limit = serializers.IntegerField(
        min_value=MIN_CHAR_LIMIT, max_value=MAX_CHAR_LIMIT, required=False, allow_null=True
    )


class MaterialsInputSerializer(serializers.Serializer):
    """고른 재료."""

    wiki_section_ids = serializers.ListField(
        child=serializers.IntegerField(min_value=1, max_value=MAX_BIGINT),
        max_length=MAX_MATERIAL_IDS,
        required=False,
        default=list,
    )
    skill_slugs = serializers.ListField(
        child=serializers.CharField(max_length=50),
        max_length=MAX_MATERIAL_IDS,
        required=False,
        default=list,
    )
    company_wiki_section_ids = serializers.ListField(
        child=serializers.IntegerField(min_value=1, max_value=MAX_BIGINT),
        max_length=MAX_MATERIAL_IDS,
        required=False,
        default=list,
    )
    posting_skills = serializers.BooleanField(required=False, default=False)


class DraftCreateSerializer(serializers.Serializer):
    """초안 생성 요청."""

    company_id = serializers.IntegerField(min_value=1, max_value=MAX_BIGINT)
    job_posting_id = serializers.IntegerField(
        min_value=1, max_value=MAX_BIGINT, required=False, allow_null=True
    )
    # 지원 직무. 직무명은 필수, 업무 설명(공고의 주요 업무 붙여 넣기)은 선택
    job_title = serializers.CharField(
        max_length=MAX_JOB_TITLE_CHARS,
        error_messages={
            "blank": "지원 직무를 입력해 주세요.",
            "required": "지원 직무를 입력해 주세요.",
        },
    )
    job_description = serializers.CharField(
        max_length=MAX_JOB_DESCRIPTION_CHARS, required=False, allow_blank=True, default=""
    )
    questions = QuestionInputSerializer(many=True, allow_empty=False, max_length=MAX_QUESTIONS)
    materials = MaterialsInputSerializer()

    def validate_questions(self, questions):
        """앞뒤 공백을 지우고 빈 문항을 막는다."""
        cleaned = []
        for item in questions:
            text = item["question"].strip()
            if not text:
                raise serializers.ValidationError("문항을 입력해 주세요.")
            cleaned.append({"question": text, "char_limit": item.get("char_limit")})
        return cleaned

    def validate_materials(self, materials):
        """중복 id를 순서를 지키며 지운다."""
        for key in ("wiki_section_ids", "skill_slugs", "company_wiki_section_ids"):
            materials[key] = list(dict.fromkeys(materials[key]))
        return materials

    def validate(self, attrs):
        """공고 요구 스킬은 공고를 골랐을 때만."""
        if attrs["materials"]["posting_skills"] and not attrs.get("job_posting_id"):
            raise serializers.ValidationError(
                {"materials": {"posting_skills": ["공고를 고르면 요구 스킬을 쓸 수 있어요."]}}
            )
        return attrs


class QuestionSerializer(serializers.ModelSerializer):
    """초안의 문항과 답변."""

    char_count = serializers.SerializerMethodField()

    class Meta:
        model = CoverLetterQuestion
        fields = [
            "id",
            "question",
            "char_limit",
            "title",
            "answer",
            "char_count",
            "evidence",
            "tips",
            "tone",
            "is_edited",
        ]

    def get_char_count(self, question) -> int:
        """공백 포함 글자 수. 소제목 줄까지 합쳐 센다."""
        return len(prompts.full_text(question.title, question.answer))


class DraftSerializer(serializers.ModelSerializer):
    """초안 상세."""

    company = serializers.SerializerMethodField()
    job_posting = serializers.SerializerMethodField()
    questions = serializers.SerializerMethodField()

    class Meta:
        model = CoverLetterDraft
        fields = [
            "id",
            "title",
            "company",
            "job_posting",
            "materials",
            "questions",
            "created_at",
            "updated_at",
        ]

    def get_company(self, draft) -> dict:
        return {"id": draft.company_id, "name": draft.company.name}

    def get_job_posting(self, draft) -> dict | None:
        posting = draft.job_posting
        if posting is None:
            return None
        return {"id": posting.id, "title": posting.title, "deadline_at": posting.deadline_at}

    def get_questions(self, draft) -> list:
        questions = draft.questions.order_by("sort_order", "id")
        return QuestionSerializer(questions, many=True).data
