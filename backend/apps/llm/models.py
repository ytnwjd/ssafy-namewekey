"""LLM 호출 기록."""

from django.conf import settings
from django.db import models


class LlmUsageLog(models.Model):
    """LLM 호출 한 번. 기능별 · 사용자별 하루 호출 한도와 크레딧 관리에 쓴다.

    개인정보 규칙: 프롬프트 · 응답 본문은 남기지 않고 숫자만 (NFR-D5).
    """

    class Feature(models.TextChoices):
        """어느 기능에서 불렀는지."""

        COVER_LETTER = "cover_letter", "AI 자소서"
        POST_DRAFT = "post_draft", "자료 공유 AI 초안"
        POST_TAGS = "post_tags", "자료 공유 태그 추천"
        PREP_PLAN = "prep_plan", "AI 준비 플랜"

    class Status(models.TextChoices):
        """호출 결과. pending은 한도를 먼저 잡아 두고 응답을 기다리는 중."""

        PENDING = "pending", "응답 대기"
        SUCCESS = "success", "성공"
        FAILED = "failed", "실패"
        TIMEOUT = "timeout", "시간 초과"

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="요청한 사용자",
        on_delete=models.SET_NULL,  # 탈퇴해도 사용량 통계는 남긴다
        null=True,
        blank=True,
        db_index=False,  # ix_llm_usage_log_user_feature_created가 대신한다
        related_name="+",
    )
    feature = models.CharField("기능", max_length=30, choices=Feature.choices)
    model = models.CharField("모델", max_length=50)
    status = models.CharField("결과", max_length=20, choices=Status.choices)
    prompt_tokens = models.IntegerField("입력 토큰", default=0)
    completion_tokens = models.IntegerField("출력 토큰", default=0)
    latency_ms = models.IntegerField("응답 시간(ms)", default=0)
    error_code = models.CharField("에러 코드", max_length=50, default="", blank=True)
    created_at = models.DateTimeField("호출 시각", auto_now_add=True)

    class Meta:
        db_table = "llm_usage_log"
        verbose_name = verbose_name_plural = "LLM 호출 기록"
        indexes = [
            models.Index(
                fields=["user", "feature", "created_at"],
                name="ix_llm_usage_log_user_feature",
            ),
        ]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(status__in=["pending", "success", "failed", "timeout"]),
                name="ck_llm_usage_log_status",
            ),
        ]

    def __str__(self):
        return f"{self.feature} · {self.status}"
