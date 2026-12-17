"""스킬 사전, 직군, 사용자 보유 기술 · 희망 직군 · 관심 기업."""

from django.conf import settings
from django.contrib.postgres.fields import ArrayField
from django.db import models

from apps.common.models import TimeStampedModel
from apps.companies.models import Company


class Skill(TimeStampedModel):
    class Category(models.TextChoices):
        LANGUAGE = "language", "언어"
        BACKEND = "backend", "백엔드"
        FRONTEND = "frontend", "프론트엔드"
        MOBILE = "mobile", "모바일"
        DATABASE = "database", "데이터베이스"
        MESSAGING = "messaging", "메시징"
        DATA = "data", "데이터"
        AI = "ai", "AI"
        INFRA = "infra", "인프라"
        DEVOPS = "devops", "DevOps"
        TOOL = "tool", "도구"
        CONCEPT = "concept", "개념"

    slug = models.CharField("슬러그", max_length=50, unique=True)
    name = models.CharField("스킬 이름", max_length=50)
    category = models.CharField("분류", max_length=20, choices=Category.choices)
    roles = ArrayField(models.TextField(), verbose_name="직군 슬러그", default=list, blank=True)
    parent = models.ForeignKey(
        "self",
        verbose_name="상위 스킬",
        on_delete=models.RESTRICT,
        null=True,
        blank=True,
        related_name="child_skills",
    )
    aliases = ArrayField(models.TextField(), verbose_name="별칭", default=list, blank=True)
    is_strict = models.BooleanField("단어 단위 인식", default=False)

    class Meta:
        db_table = "skill"
        verbose_name = verbose_name_plural = "스킬"
        constraints = [
            models.CheckConstraint(
                condition=models.Q(
                    category__in=[
                        "language",
                        "backend",
                        "frontend",
                        "mobile",
                        "database",
                        "messaging",
                        "data",
                        "ai",
                        "infra",
                        "devops",
                        "tool",
                        "concept",
                    ]
                ),
                name="ck_skill_category",
            ),
        ]

    def __str__(self):
        return self.name


class JobRole(TimeStampedModel):
    slug = models.CharField("슬러그", max_length=30, unique=True)
    name = models.CharField("직군 이름", max_length=30)
    saramin_codes = ArrayField(
        models.TextField(), verbose_name="사람인 직무 코드", default=list, blank=True
    )
    sort_order = models.SmallIntegerField("표시 순서", default=0)

    class Meta:
        db_table = "job_role"
        verbose_name = verbose_name_plural = "직군"

    def __str__(self):
        return self.name


class UserSkill(TimeStampedModel):
    class Level(models.IntegerChoices):
        NO_EXPERIENCE = 0, "경험 없음"
        BEGINNER = 1, "미숙"
        PROFICIENT = 2, "숙련"

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="사용자",
        on_delete=models.CASCADE,
        related_name="user_skills",
        db_index=False,
    )
    skill = models.ForeignKey(
        Skill, verbose_name="스킬", on_delete=models.RESTRICT, related_name="user_skills"
    )
    level = models.SmallIntegerField("숙련도", choices=Level.choices)

    class Meta:
        db_table = "user_skill"
        verbose_name = verbose_name_plural = "보유 기술"
        constraints = [
            models.UniqueConstraint(fields=["user", "skill"], name="uq_user_skill_user_skill"),
            models.CheckConstraint(
                condition=models.Q(level__in=(0, 1, 2)), name="ck_user_skill_level"
            ),
        ]

    def __str__(self):
        return f"{self.user} · {self.skill}"


class UserDesiredRole(models.Model):
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="사용자",
        on_delete=models.CASCADE,
        related_name="desired_roles",
        db_index=False,
    )
    job_role = models.ForeignKey(
        JobRole, verbose_name="직군", on_delete=models.RESTRICT, related_name="user_desired_roles"
    )
    priority = models.SmallIntegerField("희망 순위", default=1)
    created_at = models.DateTimeField("생성 시각", auto_now_add=True)

    class Meta:
        db_table = "user_desired_role"
        verbose_name = verbose_name_plural = "희망 직군"
        constraints = [
            models.UniqueConstraint(
                fields=["user", "job_role"], name="uq_user_desired_role_user_role"
            ),
            models.CheckConstraint(
                condition=models.Q(priority__in=(1, 2, 3)), name="ck_user_desired_role_priority"
            ),
        ]

    def __str__(self):
        return f"{self.user} · {self.job_role}"


class UserInterestCompany(models.Model):
    """관심 기업. 마이페이지에서 고르고, 관심 기업 뉴스 알림 · 메인 기업 뉴스가 읽는다.

    공고 스크랩과는 별개다 (스크랩은 공고 단위).
    """

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="사용자",
        on_delete=models.CASCADE,
        related_name="interest_companies",
        db_index=False,  # (user, company) 유니크 인덱스가 user로 시작한다
    )
    company = models.ForeignKey(
        Company,
        verbose_name="기업",
        on_delete=models.RESTRICT,  # 기업을 합칠 때는 남길 기업으로 옮긴다
        related_name="interested_users",
        db_index=False,  # 아래 ix_user_interest_company
    )
    created_at = models.DateTimeField("생성 시각", auto_now_add=True)

    class Meta:
        db_table = "user_interest_company"
        verbose_name = verbose_name_plural = "관심 기업"
        constraints = [
            models.UniqueConstraint(
                fields=["user", "company"], name="uq_user_interest_company_user_company"
            ),
        ]
        indexes = [
            # 뉴스 알림 때 "이 기업을 관심 등록한 사람" 찾기
            # 이름은 Django 30자 제한으로 ERD(ix_user_interest_company_company)보다 짧다
            models.Index(fields=["company"], name="ix_user_interest_company"),
        ]

    def __str__(self):
        return f"{self.user} · {self.company}"
