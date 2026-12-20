"""AI 자소서 초안과 문항."""

from django.conf import settings
from django.db import models

from apps.common.models import TimeStampedModel


class CoverLetterDraft(TimeStampedModel):
    """AI 자소서 초안. 본인만 본다 (다른 사람 요청은 404)."""

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="사용자",
        on_delete=models.CASCADE,
        db_index=False,  # ix_cover_letter_draft_user_updated가 대신한다
        related_name="cover_letter_drafts",
    )
    company = models.ForeignKey(
        "companies.Company",
        verbose_name="기업",
        on_delete=models.RESTRICT,
        related_name="cover_letter_drafts",
    )
    job_posting = models.ForeignKey(
        "jobs.JobPosting",
        verbose_name="지원 공고",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="cover_letter_drafts",
    )
    title = models.CharField("제목", max_length=100)
    # 고른 재료. 초안을 다시 열면 그대로 채운다.
    # 예: {"wiki_section_ids": [12], "skill_slugs": ["django"], "company_wiki_section_ids": [3],
    #      "posting_skills": true}
    materials = models.JSONField("고른 재료", default=dict, blank=True)

    class Meta:
        db_table = "cover_letter_draft"
        verbose_name = verbose_name_plural = "자소서 초안"
        indexes = [
            models.Index(fields=["user", "updated_at"], name="ix_cover_letter_draft_user_upd"),
        ]

    def __str__(self):
        return self.title


class CoverLetterQuestion(TimeStampedModel):
    """자소서 문항과 답변."""

    class Tone(models.TextChoices):
        """문항 다시 쓰기의 말투."""

        DEFAULT = "default", "기본"
        CONCISE = "concise", "간결하게"
        SPECIFIC = "specific", "구체적으로"

    draft = models.ForeignKey(
        CoverLetterDraft,
        verbose_name="초안",
        on_delete=models.CASCADE,
        db_index=False,  # ix_cover_letter_question_draft_order가 대신한다
        related_name="questions",
    )
    sort_order = models.SmallIntegerField("문항 순서", default=0)
    question = models.TextField("문항")
    char_limit = models.SmallIntegerField("글자 수 제한", null=True, blank=True)
    # 소제목은 답변 앞에 "[소제목]" 줄로 붙여 낸다. 글자 수 제한은 둘을 합쳐 센다
    title = models.CharField("소제목", max_length=30, default="", blank=True)
    answer = models.TextField("답변", default="", blank=True)
    tone = models.CharField("말투", max_length=20, choices=Tone.choices, default=Tone.DEFAULT)
    # 답변에 쓴 근거. 예: [{"type": "wiki_section", "id": 12, "label": "우리반 위키"}]
    evidence = models.JSONField("사용한 근거", default=list, blank=True)
    # 답변을 더 구체적으로 만들려면 위키에 적을 것. 예: ["개선 전 수치를 적어 보세요."]
    tips = models.JSONField("보완 제안", default=list, blank=True)
    is_edited = models.BooleanField("직접 수정", default=False)
    generated_at = models.DateTimeField("AI가 쓴 시각", null=True, blank=True)

    class Meta:
        db_table = "cover_letter_question"
        verbose_name = verbose_name_plural = "자소서 문항"
        indexes = [
            models.Index(fields=["draft", "sort_order"], name="ix_cover_letter_question_order"),
        ]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(tone__in=["default", "concise", "specific"]),
                name="ck_cover_letter_question_tone",
            ),
        ]

    def __str__(self):
        return self.question[:30]
