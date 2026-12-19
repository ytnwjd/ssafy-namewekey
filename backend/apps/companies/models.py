"""기업 (ERD company). 뉴스 · 기업 위키 · 채용 공고가 모두 이 테이블을 가리킨다."""

import re

from django.conf import settings
from django.contrib.postgres.fields import ArrayField
from django.contrib.postgres.indexes import GinIndex
from django.db import models

from apps.common.models import TimeStampedModel

_SPACES = re.compile(r"\s+")


def make_name_key(name):
    """중복 검사용 키. 공백을 모두 빼고 소문자로 바꾼다. 예: "LG CNS" → "lgcns"."""
    return _SPACES.sub("", name).lower()


class Company(TimeStampedModel):
    """기업. 시드 기업(is_featured)과 사용자가 추가한 기업을 한 테이블에 둔다."""

    name = models.CharField("기업 이름", max_length=100, unique=True)
    # 저장할 때 name에서 다시 만든다 (save 참고)
    name_key = models.CharField("중복 검사 키", max_length=100, unique=True, editable=False)
    aliases = ArrayField(models.TextField(), verbose_name="별칭", default=list, blank=True)
    industry = models.CharField("업종", max_length=30, default="", blank=True)
    logo_image = models.CharField("로고 경로", max_length=255, default="", blank=True)
    homepage_url = models.URLField("홈페이지", max_length=200, default="", blank=True)
    is_featured = models.BooleanField("시드 기업", default=False)
    is_hidden = models.BooleanField("숨김", default=False)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="추가한 사용자",
        on_delete=models.SET_NULL,  # 탈퇴해도 기업은 남긴다
        null=True,
        blank=True,
        related_name="created_companies",
    )

    class Meta:
        db_table = "company"
        verbose_name = verbose_name_plural = "기업"
        indexes = [GinIndex(fields=["aliases"], name="ix_company_aliases")]

    def __str__(self):
        return self.name

    def save(self, *args, **kwargs):
        """name_key를 name에 맞춘 뒤 저장한다.

        update_fields에 name이 있으면 name_key도 같이 쓴다.
        """
        self.name_key = make_name_key(self.name)
        update_fields = kwargs.get("update_fields")

        if update_fields is not None and "name" in update_fields:
            kwargs["update_fields"] = {*update_fields, "name_key"}

        super().save(*args, **kwargs)
