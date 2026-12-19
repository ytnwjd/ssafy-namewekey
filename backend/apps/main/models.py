"""메인 화면 데이터. 지금은 공지만 있다."""

from django.conf import settings
from django.db import models

from apps.common.models import TimeStampedModel


class Notice(TimeStampedModel):
    """공지. 반이 없으면 모든 반 공지(루트), 있으면 그 반 공지(반장 · 루트).

    지우지 않고 is_active=False로 내린다. 사용자는 모든 반 공지와 자기 반 공지를 본다.
    """

    classroom = models.ForeignKey(
        "accounts.Classroom",
        verbose_name="반",
        on_delete=models.RESTRICT,
        null=True,
        blank=True,
        db_column="class_id",
        db_index=False,  # ix_notice_class_active_created가 대신한다
        related_name="notices",
    )
    # 탈퇴해도 공지는 남긴다
    author = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="작성한 관리자",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="notices",
    )
    title = models.CharField("제목", max_length=150)
    body = models.TextField("본문", default="", blank=True)
    is_pinned = models.BooleanField("고정", default=False)
    is_active = models.BooleanField("게시 중", default=True)

    class Meta:
        db_table = "notice"
        verbose_name = verbose_name_plural = "공지"
        indexes = [
            models.Index(
                fields=["classroom", "is_active", "created_at"],
                name="ix_notice_class_active_created",
            ),
        ]

    def __str__(self):
        return self.title
