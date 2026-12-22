"""검색 로그. 인기 검색어 집계에 쓴다."""

from django.conf import settings
from django.db import models


class SearchLog(models.Model):
    """통합 검색 한 번 (첫 페이지 요청만 남긴다)."""

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="검색한 사람",
        on_delete=models.SET_NULL,  # 탈퇴해도 집계는 남긴다
        null=True,
        blank=True,
        related_name="+",
    )
    keyword = models.CharField("검색어", max_length=100)
    search_type = models.CharField("검색 범위", max_length=10)
    result_count = models.IntegerField("결과 수")
    created_at = models.DateTimeField("검색 시각", auto_now_add=True)

    class Meta:
        db_table = "search_log"
        verbose_name = verbose_name_plural = "검색 로그"
        indexes = [models.Index(fields=["created_at"], name="ix_search_log_created")]

    def __str__(self):
        return self.keyword
