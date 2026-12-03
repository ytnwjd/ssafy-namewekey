"""베타 피드백 모델 (ERD feedback)."""

from django.conf import settings
from django.db import models

from apps.common.models import TimeStampedModel


class Feedback(TimeStampedModel):
    """사용자가 보낸 버그 신고 · 불편 · 제안. 루트 관리자가 확인하고 처리 상태를 바꾼다."""

    class Category(models.TextChoices):
        """피드백 유형."""

        BUG = "bug", "버그"
        INCONVENIENCE = "inconvenience", "불편"
        IDEA = "idea", "제안"

    class Status(models.TextChoices):
        """처리 상태."""

        NEW = "new", "새로 옴"
        CHECKED = "checked", "확인함"
        DONE = "done", "반영함"

    # 보낸 사람
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="보낸 사람",
        on_delete=models.SET_NULL,  # 탈퇴해도 피드백은 남긴다
        null=True,
        blank=True,
        related_name="feedbacks",
    )

    classroom = models.ForeignKey(
        "accounts.Classroom",
        verbose_name="보낸 사람의 반",
        on_delete=models.RESTRICT,
        null=True,
        blank=True,
        db_column="class_id",
        related_name="feedbacks",
    )

    # 피드백 내용
    category = models.CharField("유형", max_length=20, choices=Category.choices)
    page_path = models.CharField("보낸 화면 경로", max_length=200, blank=True, default="")
    content = models.TextField("내용")
    screenshot = models.CharField("스크린샷 경로", max_length=255, blank=True, default="")

    # 관리자 처리
    status = models.CharField(
        "처리 상태", max_length=20, choices=Status.choices, default=Status.NEW
    )
    admin_memo = models.CharField("처리 메모", max_length=500, blank=True, default="")

    handled_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="확인한 관리자",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="handled_feedbacks",
    )

    class Meta:
        db_table = "feedback"
        verbose_name = verbose_name_plural = "피드백"
        indexes = [
            models.Index(fields=["status", "created_at"], name="ix_feedback_status_created"),
        ]
        
        # 정해진 값만 저장되게 DB에서도 막는다
        constraints = [
            models.CheckConstraint(
                condition=models.Q(category__in=["bug", "inconvenience", "idea"]),
                name="ck_feedback_category",
            ),
            models.CheckConstraint(
                condition=models.Q(status__in=["new", "checked", "done"]),
                name="ck_feedback_status",
            ),
        ]

    def __str__(self):
        """admin 등에서 유형과 내용 앞부분으로 보여 준다."""
        return f"[{self.get_category_display()}] {self.content[:30]}"
