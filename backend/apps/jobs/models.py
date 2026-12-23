"""채용 공고, 요구 스킬, 스크랩 및 사용자별 매칭 점수."""

from django.conf import settings
from django.contrib.postgres.fields import ArrayField
from django.db import models

from apps.common.models import TimeStampedModel


class JobPosting(TimeStampedModel):
    """수집 및 정제된 채용 공고."""

    class CareerType(models.TextChoices):
        NEW = "new", "신입"
        EXPERIENCED = "experienced", "경력"
        ANY = "any", "무관"

    source = models.CharField("공고 출처", max_length=20, default="saramin")
    source_id = models.CharField("출처 공고 ID", max_length=50)
    url = models.URLField("원본 공고 링크", max_length=500)

    company = models.ForeignKey(
        "companies.Company",
        verbose_name="기업",
        on_delete=models.RESTRICT,
        null=True,
        blank=True,
        related_name="job_postings",
    )

    company_name_raw = models.CharField("원본 기업명", max_length=100)
    title = models.CharField("공고 제목", max_length=200)
    description = models.TextField("공고 본문", default="", blank=True)

    keywords = ArrayField(
        models.TextField(),
        verbose_name="공고 키워드",
        default=list,
        blank=True,
    )
    source_job_codes = ArrayField(
        models.TextField(),
        verbose_name="출처 직무 코드",
        default=list,
        blank=True,
    )
    job_roles = ArrayField(
        models.TextField(),
        verbose_name="직군 슬러그",
        default=list,
        blank=True,
    )

    location = models.CharField("근무 지역", max_length=100, default="", blank=True)
    career_type = models.CharField(
        "경력 구분",
        max_length=20,
        choices=CareerType.choices,
        null=True,
        blank=True,
    )
    career_min = models.SmallIntegerField("최소 경력", null=True, blank=True)
    career_max = models.SmallIntegerField("최대 경력", null=True, blank=True)
    employment_type = models.CharField("고용 형태", max_length=30, default="", blank=True)
    education = models.CharField("학력 조건", max_length=200, default="", blank=True)
    salary_text = models.CharField("급여 정보", max_length=100, default="", blank=True)

    posted_at = models.DateTimeField("공고 등록 시각", null=True, blank=True)
    deadline_at = models.DateTimeField("공고 마감 시각", null=True, blank=True)
    is_always_open = models.BooleanField("상시 채용", default=False)

    class Meta:
        db_table = "job_posting"
        verbose_name = verbose_name_plural = "채용 공고"

        constraints = [
            models.UniqueConstraint(
                fields=["source", "source_id"],
                name="uq_job_posting_source",
            ),
            models.CheckConstraint(
                condition=models.Q(career_type__in=("new", "experienced", "any")),
                name="ck_job_posting_career_type",
            ),
        ]

        indexes = [
            models.Index(
                fields=["deadline_at"],
                name="ix_job_posting_deadline",
            ),
        ]

    def __str__(self):
        return self.title


class JobPostingSkill(models.Model):
    """채용 공고에서 추출한 요구 스킬."""

    job_posting = models.ForeignKey(
        JobPosting,
        verbose_name="채용 공고",
        on_delete=models.CASCADE,
        related_name="posting_skills",
        db_index=False,
    )
    skill = models.ForeignKey(
        "profiles.Skill",
        verbose_name="스킬",
        on_delete=models.RESTRICT,
        related_name="job_posting_skills",
        db_index=False,
    )
    is_required = models.BooleanField("필수 스킬", default=True)
    alternative_group = models.PositiveIntegerField("선택 기술 그룹", null=True, blank=True)

    class Meta:
        db_table = "job_posting_skill"
        verbose_name = verbose_name_plural = "공고 요구 스킬"

        constraints = [
            models.UniqueConstraint(
                fields=["job_posting", "skill"],
                name="uq_job_posting_skill_posting_skill",
            ),
        ]

        indexes = [
            models.Index(
                fields=["skill"],
                name="ix_job_posting_skill_skill",
            ),
        ]

    def __str__(self):
        return f"{self.job_posting} · {self.skill}"


class JobScrap(TimeStampedModel):
    """사용자가 스크랩한 채용 공고."""

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="사용자",
        on_delete=models.CASCADE,
        related_name="job_scraps",
        db_index=False,
    )
    job_posting = models.ForeignKey(
        JobPosting,
        verbose_name="채용 공고",
        on_delete=models.CASCADE,
        related_name="scraps",
    )
    memo = models.TextField("스크랩 메모", default="", blank=True)

    class Meta:
        db_table = "job_scrap"
        verbose_name = verbose_name_plural = "채용 공고 스크랩"

        constraints = [
            models.UniqueConstraint(
                fields=["user", "job_posting"],
                name="uq_job_scrap_user_posting",
            ),
        ]

    def __str__(self):
        return f"{self.user} · {self.job_posting}"


class JobMatchScore(models.Model):
    """사용자별 채용 공고 매칭 점수."""

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="사용자",
        on_delete=models.CASCADE,
        related_name="job_match_scores",
        db_index=False,
    )
    job_posting = models.ForeignKey(
        JobPosting,
        verbose_name="채용 공고",
        on_delete=models.CASCADE,
        related_name="match_scores",
    )
    score = models.SmallIntegerField("매칭 점수")

    matched_skill_slugs = ArrayField(
        models.TextField(),
        verbose_name="일치 스킬",
        default=list,
        blank=True,
    )
    missing_skill_slugs = ArrayField(
        models.TextField(),
        verbose_name="부족 스킬",
        default=list,
        blank=True,
    )

    is_role_matched = models.BooleanField("희망 직군 일치", default=False)
    computed_at = models.DateTimeField("점수 계산 시각")

    class Meta:
        db_table = "job_match_score"
        verbose_name = verbose_name_plural = "채용 공고 매칭 점수"

        constraints = [
            models.UniqueConstraint(
                fields=["user", "job_posting"],
                name="uq_job_match_score_user_posting",
            ),
            models.CheckConstraint(
                condition=models.Q(score__gte=0, score__lte=100),
                name="ck_job_match_score_range",
            ),
        ]

        indexes = [
            models.Index(
                fields=["user", "score"],
                name="ix_job_match_score_user_score",
            ),
        ]

    def __str__(self):
        return f"{self.user} · {self.job_posting} · {self.score}"
