"""반 · 사용자 모델 (ERD class, app_user)."""

from django.contrib.auth.models import AbstractUser
from django.db import models

from apps.accounts.managers import UserManager
from apps.common.models import TimeStampedModel


class Classroom(TimeStampedModel):
    """반. 모델 이름은 Classroom이다."""

    name = models.CharField("반 이름", max_length=50, unique=True)
    cohort = models.SmallIntegerField("기수")
    region = models.CharField("캠퍼스", max_length=20)
    class_number = models.SmallIntegerField("반 번호")
    is_active = models.BooleanField("가입 화면에 표시", default=True)

    class Meta:
        db_table = "class"
        verbose_name = verbose_name_plural = "반"
        constraints = [
            models.UniqueConstraint(
                fields=["cohort", "region", "class_number"],
                name="uq_class_cohort_region_number",
            )
        ]

    def __str__(self):
        """admin 등에서 반 이름으로 보여 준다."""
        return self.name


class User(AbstractUser, TimeStampedModel):
    """사용자. 이메일로 로그인하고 프로필 정보까지 한 테이블에 둔다."""

    class Role(models.TextChoices):
        """권한 역할."""

        MEMBER = "member", "일반"
        LEADER = "leader", "반장"
        ROOT = "root", "루트 관리자"

    class Status(models.TextChoices):
        """가입 승인 상태."""

        PENDING = "pending", "승인 대기"
        APPROVED = "approved", "승인"
        REJECTED = "rejected", "거절"

    username = None
    first_name = None
    last_name = None
    date_joined = None  # created_at을 가입 신청 시각으로 쓴다

    email = models.EmailField("이메일", max_length=254, unique=True)

    name = models.CharField("실명", max_length=30)
    classroom = models.ForeignKey(
        Classroom,
        verbose_name="반",
        on_delete=models.RESTRICT,
        null=True,
        blank=True,
        db_column="class_id",
        db_index=False,  # ix_app_user_class_status가 대신한다
        related_name="users",
    )
    role = models.CharField("역할", max_length=20, choices=Role.choices, default=Role.MEMBER)
    status = models.CharField(
        "가입 상태", max_length=20, choices=Status.choices, default=Status.PENDING
    )
    rejected_reason = models.CharField("거절 사유", max_length=200, blank=True, default="")
    reviewed_at = models.DateTimeField("처리 시각", null=True, blank=True)
    reviewed_by = models.ForeignKey(
        "self",
        verbose_name="처리한 관리자",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="reviewed_users",
    )

    headline = models.CharField("한 줄 소개", max_length=100, blank=True, default="")
    profile_image = models.CharField("프로필 사진 경로", max_length=255, blank=True, default="")
    github_url = models.URLField("GitHub", max_length=200, blank=True, default="")

    main_layout = models.JSONField("메인 위젯 배치", default=dict, blank=True)
    notification_settings = models.JSONField("알림 설정", default=dict, blank=True)

    terms_agreed_at = models.DateTimeField("약관 동의 시각")
    is_demo_consented = models.BooleanField("시연 활용 동의", default=False)

    USERNAME_FIELD = "email"
    EMAIL_FIELD = "email"
    REQUIRED_FIELDS = ["name"]

    objects = UserManager()

    class Meta:
        db_table = "app_user"
        verbose_name = verbose_name_plural = "사용자"
        indexes = [
            models.Index(fields=["classroom", "status"], name="ix_app_user_class_status"),
        ]

    def __str__(self):
        """admin 등에서 실명과 이메일로 보여 준다."""
        return f"{self.name} <{self.email}>"

    def get_full_name(self):
        """성 · 이름 컬럼이 없으므로 실명을 돌려준다."""
        return self.name

    def get_short_name(self):
        """성 · 이름 컬럼이 없으므로 실명을 돌려준다."""
        return self.name
