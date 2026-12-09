"""자료 공유 글.

같은 반 안에서만 보인다. 임시 저장(draft)은 작성자만, 숨김 · 삭제 글은 목록에서 빠진다.
첨부 파일(post_attachment) · 좋아요(post_like)는 각 기능을 만들 때 추가한다.
"""

from django.conf import settings
from django.contrib.postgres.fields import ArrayField
from django.contrib.postgres.indexes import GinIndex
from django.db import models

from apps.common.models import TimeStampedModel


class Post(TimeStampedModel):
    """자료 공유 글 하나."""

    class Status(models.TextChoices):
        """게시 상태."""

        DRAFT = "draft", "임시 저장"
        PUBLISHED = "published", "게시"

    class Category(models.TextChoices):
        """자료 종류 (기능 명세 '게시글 목록'의 5개)."""

        CODING_TEST = "coding_test", "코테"
        INTERVIEW = "interview", "면접"
        COVER_LETTER = "cover_letter", "자소서"
        TECH = "tech", "기술"
        ETC = "etc", "기타"

    classroom = models.ForeignKey(
        "accounts.Classroom",
        verbose_name="반",
        on_delete=models.RESTRICT,
        db_column="class_id",
        db_index=False,  # ix_post_class_status_published가 대신한다
        related_name="posts",
    )
    # 탈퇴하면 null → "탈퇴한 사용자" (임시 저장 글은 탈퇴 처리에서 지운다)
    author = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="작성자",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="posts",
    )
    status = models.CharField(
        "상태", max_length=20, choices=Status.choices, default=Status.PUBLISHED
    )
    category = models.CharField("종류", max_length=20, choices=Category.choices)
    title = models.CharField("제목", max_length=150)
    body = models.TextField("본문", default="", blank=True)
    tags = ArrayField(models.TextField(), verbose_name="태그", default=list, blank=True)
    # 본문에서 인식한 스킬 slug (검색 · 추천용, 스킬 인식을 붙일 때 채운다)
    skill_slugs = ArrayField(models.TextField(), verbose_name="스킬", default=list, blank=True)
    company = models.ForeignKey(
        "companies.Company",
        verbose_name="관련 기업",
        on_delete=models.RESTRICT,
        null=True,
        blank=True,
        related_name="posts",
    )
    # AI 초안의 재료. 화면에는 안 보이고 "AI 다시 작성"에 쓴다
    source_text = models.TextField("AI 재료 글", default="", blank=True)
    is_ai_drafted = models.BooleanField("AI 초안으로 시작", default=False)
    like_count = models.IntegerField("좋아요 수", default=0)
    view_count = models.IntegerField("조회 수", default=0)
    is_hidden = models.BooleanField("숨김", default=False)
    published_at = models.DateTimeField("게시 시각", null=True, blank=True)
    deleted_at = models.DateTimeField("삭제 시각", null=True, blank=True)

    class Meta:
        db_table = "post"
        verbose_name = verbose_name_plural = "자료 공유 글"
        indexes = [
            models.Index(
                fields=["classroom", "status", "published_at"],
                name="ix_post_class_status_published",
            ),
            models.Index(
                fields=["classroom", "status", "like_count"], name="ix_post_class_status_likes"
            ),
            GinIndex(fields=["tags"], name="ix_post_tags"),
        ]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(status__in=["draft", "published"]), name="ck_post_status"
            ),
            models.CheckConstraint(
                condition=models.Q(
                    category__in=["coding_test", "interview", "cover_letter", "tech", "etc"]
                ),
                name="ck_post_category",
            ),
        ]

    def __str__(self):
        return self.title
