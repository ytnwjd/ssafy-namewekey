"""여러 앱이 같이 쓰는 모델."""

from django.conf import settings
from django.db import models


class TimeStampedModel(models.Model):
    """생성 · 수정 시각을 가진 추상 모델."""

    created_at = models.DateTimeField("생성 시각", auto_now_add=True)
    updated_at = models.DateTimeField("수정 시각", auto_now=True)

    class Meta:
        abstract = True


class BannedWord(TimeStampedModel):
    """금칙어. 위키 · 자료 글 · 채팅 메시지를 저장할 때 검사한다.

    반이 없으면 모든 반에 적용(루트가 등록), 있으면 그 반에만 적용(반장이 등록).
    """

    word = models.CharField("단어", max_length=50)
    classroom = models.ForeignKey(
        "accounts.Classroom",
        verbose_name="적용 반",
        on_delete=models.RESTRICT,
        null=True,
        blank=True,
        db_column="class_id",
        related_name="banned_words",
    )
    is_active = models.BooleanField("사용 중", default=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="등록한 관리자",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="+",
    )

    class Meta:
        db_table = "banned_word"
        verbose_name = verbose_name_plural = "금칙어"
        constraints = [
            # 모든 반 단어(class_id null)끼리도 중복을 막는다 (PostgreSQL 15+)
            models.UniqueConstraint(
                fields=["word", "classroom"],
                name="uq_banned_word_word_class",
                nulls_distinct=False,
            ),
        ]

    def __str__(self):
        return self.word
