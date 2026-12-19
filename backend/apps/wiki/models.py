"""위키 문서 · 섹션 · 편집 이력.

개인 위키와 기업 위키를 한 테이블에 두고 doc_type으로 구분한다.
편집 · 권한 단위는 섹션이고, 섹션을 저장할 때마다 섹션 전체를 이력으로 남긴다.
"""

from django.conf import settings
from django.db import models

from apps.common.models import TimeStampedModel


class WikiDocument(TimeStampedModel):
    """위키 문서. 개인 위키는 사용자당 1개, 기업 위키는 기업당 1개."""

    class DocType(models.TextChoices):
        """문서 종류."""

        PERSONAL = "personal", "개인 위키"
        COMPANY = "company", "기업 위키"

    doc_type = models.CharField("문서 종류", max_length=20, choices=DocType.choices)
    title = models.CharField("제목", max_length=100)
    # unique는 Meta의 uq_wiki_document_owner로 건다 (ERD 이름에 맞추려고 OneToOne을 쓰지 않음)
    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="주인",
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        db_index=False,  # uq_wiki_document_owner가 대신한다
        related_name="wiki_documents",
    )
    company = models.OneToOneField(
        "companies.Company",
        verbose_name="기업",
        on_delete=models.RESTRICT,
        null=True,
        blank=True,
        related_name="wiki_document",
    )
    classroom = models.ForeignKey(
        "accounts.Classroom",
        verbose_name="반",
        on_delete=models.RESTRICT,
        null=True,
        blank=True,
        db_column="class_id",
        db_index=False,  # ix_wiki_document_class_updated가 대신한다
        related_name="wiki_documents",
    )
    view_count = models.IntegerField("조회 수", default=0)
    edit_count = models.IntegerField("편집 수", default=0)
    is_hidden = models.BooleanField("숨김", default=False)
    deleted_at = models.DateTimeField("삭제 시각", null=True, blank=True)

    class Meta:
        db_table = "wiki_document"
        verbose_name = verbose_name_plural = "위키 문서"
        indexes = [
            models.Index(fields=["classroom", "updated_at"], name="ix_wiki_document_class_updated"),
        ]
        constraints = [
            models.UniqueConstraint(fields=["owner"], name="uq_wiki_document_owner"),
            models.CheckConstraint(
                condition=models.Q(doc_type__in=["personal", "company"]),
                name="ck_wiki_document_doc_type",
            ),
        ]

    def __str__(self):
        return f"{self.get_doc_type_display()} · {self.title}"


class WikiSection(TimeStampedModel):
    """위키 섹션. 편집 단위이자 권한 단위."""

    class TemplateKey(models.TextChoices):
        """개인 위키 기본 섹션 종류. 사용자가 추가한 섹션은 빈 문자열."""

        PROFILE = "profile", "프로필"
        JOB_STATUS = "job_status", "취준 현황"
        QUOTES = "quotes", "어록"
        TMI = "tmi", "TMI"

    class EditScope(models.TextChoices):
        """누가 고칠 수 있는지."""

        OWNER = "owner", "주인만"
        CLASS = "class", "같은 반 누구나"
        ALL = "all", "승인된 사용자 누구나"

    document = models.ForeignKey(
        WikiDocument,
        verbose_name="문서",
        on_delete=models.CASCADE,
        db_index=False,  # ix_wiki_section_document_order가 대신한다
        related_name="sections",
    )
    # 한 단계까지만 (상위 섹션의 parent는 null). 서버에서 검사한다
    parent = models.ForeignKey(
        "self",
        verbose_name="상위 섹션",
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="children",
    )
    # 기업 위키 key는 기업 분석 문서를 만들 때 정한다 (ERD). 그래서 choices로 묶지 않는다
    template_key = models.CharField("기본 섹션 종류", max_length=30, default="", blank=True)
    heading = models.CharField("섹션 제목", max_length=100)
    body = models.TextField("본문", default="", blank=True)
    sort_order = models.SmallIntegerField("표시 순서", default=0)
    edit_scope = models.CharField("편집 권한", max_length=20, choices=EditScope.choices)
    version = models.IntegerField("버전", default=1)
    is_hidden = models.BooleanField("숨김", default=False)
    last_edited_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="마지막으로 고친 사람",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="+",
    )

    class Meta:
        db_table = "wiki_section"
        verbose_name = verbose_name_plural = "위키 섹션"
        indexes = [
            models.Index(fields=["document", "sort_order"], name="ix_wiki_section_document_order"),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=["document", "template_key"],
                condition=~models.Q(template_key=""),
                name="uq_wiki_section_document_template",
            ),
            models.CheckConstraint(
                condition=models.Q(edit_scope__in=["owner", "class", "all"]),
                name="ck_wiki_section_edit_scope",
            ),
        ]

    def __str__(self):
        return self.heading


class WikiRevision(models.Model):
    """섹션 편집 이력. 섹션 전체 스냅샷이고 본문은 고치지 않는다 (숨김 표시만 바뀜)."""

    section = models.ForeignKey(
        WikiSection,
        verbose_name="섹션",
        on_delete=models.CASCADE,
        db_index=False,  # uq_wiki_revision_section_version이 대신한다
        related_name="revisions",
    )
    # 문서 전체 이력을 섹션을 거치지 않고 조회하려고 같이 저장한다
    document = models.ForeignKey(
        WikiDocument,
        verbose_name="문서",
        on_delete=models.CASCADE,
        db_index=False,  # ix_wiki_revision_doc_created가 대신한다
        related_name="revisions",
    )
    version = models.IntegerField("버전")
    heading = models.CharField("섹션 제목", max_length=100)
    body = models.TextField("본문")
    editor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="고친 사람",
        on_delete=models.SET_NULL,  # 탈퇴하면 "탈퇴한 사용자"로 보여 준다
        null=True,
        blank=True,
        related_name="+",
    )
    summary = models.CharField("편집 요약", max_length=200, default="", blank=True)
    is_hidden = models.BooleanField("숨긴 버전", default=False)
    hidden_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="숨긴 사람",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="+",
    )
    created_at = models.DateTimeField("편집 시각", auto_now_add=True)

    class Meta:
        db_table = "wiki_revision"
        verbose_name = verbose_name_plural = "위키 편집 이력"
        indexes = [
            # Django 인덱스 이름은 30자까지라 ERD의 ix_wiki_revision_document_created를 줄였다
            models.Index(fields=["document", "created_at"], name="ix_wiki_revision_doc_created"),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=["section", "version"], name="uq_wiki_revision_section_version"
            ),
        ]

    def __str__(self):
        return f"{self.section_id} v{self.version}"
