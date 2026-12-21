"""검색 인덱스 정의와 DB 행 → ES 문서 변환.

인덱스는 종류마다 하나 (위키 · 자료 · 공고). 실제 인덱스 이름은 {별칭}-{만든 시각}이고,
검색 · 색인은 별칭({prefix}-wiki 등)으로만 한다. 재색인은 새 인덱스를 다 채운 뒤 별칭을 옮긴다.

색인하는 것은 "누가 봐도 되는 상태"인 행뿐이다.
- 위키: 삭제 · 숨김이 아닌 문서. 숨긴 기업의 기업 위키는 뺀다.
  숨긴 섹션과 그 하위 섹션은 본문에서 뺀다
- 자료: 게시된 글 중 삭제 · 숨김이 아닌 것 (임시 저장은 작성자만 보므로 넣지 않는다)
- 공고: 전부 (공용)
반 범위(내 반 문서만)는 검색할 때 classroom_id로 거르고, 결과는 DB 권한으로 한 번 더 확인한다.
"""

from collections.abc import Callable
from dataclasses import dataclass

from django.conf import settings

from apps.companies.models import Company
from apps.jobs.models import JobPosting
from apps.posts.models import Post
from apps.wiki.models import WikiDocument, WikiSection

# 한국어 형태소 분석 (nori). 영문 기술 이름은 소문자로 맞춘다
ANALYSIS = {
    "tokenizer": {
        "korean_tokenizer": {
            "type": "nori_tokenizer",
            # "백엔드개발자"를 원형과 "백엔드 · 개발자"로 같이 색인해 부분 검색이 되게
            "decompound_mode": "mixed",
        }
    },
    "analyzer": {
        "korean": {
            "type": "custom",
            "tokenizer": "korean_tokenizer",
            "filter": ["lowercase", "nori_readingform", "nori_part_of_speech"],
        }
    },
}

TEXT = {"type": "text", "analyzer": "korean"}
INDEX_SETTINGS = {"number_of_shards": 1, "number_of_replicas": 0, "analysis": ANALYSIS}


def _iso(value):
    return value.isoformat() if value else None


@dataclass(frozen=True)
class IndexSpec:
    """인덱스 하나의 매핑 · 검색 필드 · DB 조회 방법."""

    kind: str
    mappings: dict
    # 검색할 필드와 가중치 (multi_match fields)
    fields: tuple[str, ...]
    # 하이라이트할 필드. 앞에 있는 필드의 조각을 미리보기로 쓴다
    highlight_fields: tuple[str, ...]
    # 색인할 행 전부 (QuerySet)와 행 → ES 문서 변환
    queryset: Callable
    to_document: Callable
    # since 이후에 바뀐 행의 pk (숨김 · 삭제 표시된 것 포함). 재색인 뒤 따라잡기에 쓴다
    changed_since: Callable
    preview_field: str = "body"

    @property
    def alias(self):
        """검색 · 색인에 쓰는 별칭."""
        return f"{settings.SEARCH_INDEX_PREFIX}-{self.kind}"


# ── 위키 ─────────────────────────────────────────────


def wiki_queryset():
    """색인할 위키 문서 (섹션까지 미리 읽는다)."""
    return (
        WikiDocument.objects.filter(deleted_at__isnull=True, is_hidden=False)
        .exclude(doc_type=WikiDocument.DocType.COMPANY, company__is_hidden=True)
        .select_related("company")
        .prefetch_related("sections")
        .order_by("pk")
    )


def wiki_body(document):
    """보이는 섹션의 제목 · 본문을 문서 순서대로 이어 붙인다."""
    sections = list(document.sections.all())
    hidden = {s.pk for s in sections if s.is_hidden}
    visible = [s for s in sections if not s.is_hidden and s.parent_id not in hidden]
    children = {}
    for section in visible:
        if section.parent_id is not None:
            children.setdefault(section.parent_id, []).append(section)

    def ordered(items):
        return sorted(items, key=lambda s: (s.sort_order, s.pk))

    parts = []
    for top in ordered(s for s in visible if s.parent_id is None):
        for section in [top, *ordered(children.get(top.pk, []))]:
            parts.append(section.heading)
            if section.body:
                parts.append(section.body)
    return "\n".join(parts)


def wiki_document(document):
    """위키 문서 → ES 문서."""
    return {
        "doc_type": document.doc_type,
        "classroom_id": document.classroom_id,
        "title": document.title,
        "body": wiki_body(document),
        "updated_at": _iso(document.updated_at),
    }


# ── 자료 ─────────────────────────────────────────────


def post_queryset():
    """색인할 자료 글."""
    return (
        Post.objects.filter(status=Post.Status.PUBLISHED, deleted_at__isnull=True, is_hidden=False)
        .select_related("company")
        .order_by("pk")
    )


def post_document(post):
    """자료 글 → ES 문서."""
    return {
        "classroom_id": post.classroom_id,
        "category": post.category,
        "title": post.title,
        "body": post.body,
        "tags": list(post.tags),
        "company_name": post.company.name if post.company_id else "",
        "published_at": _iso(post.published_at),
    }


# ── 공고 ─────────────────────────────────────────────


def job_queryset():
    """색인할 공고."""
    return JobPosting.objects.order_by("pk")


def job_document(job):
    """공고 → ES 문서."""
    return {
        "title": job.title,
        "company_name": job.company_name_raw,
        "description": job.description,
        "keywords": list(job.keywords),
        "location": job.location,
        "deadline_at": _iso(job.deadline_at),
        "is_always_open": job.is_always_open,
        "posted_at": _iso(job.posted_at),
    }


def wiki_changed_since(since):
    """문서 · 섹션 · 기업 중 하나라도 since 뒤에 바뀐 위키."""
    pks = set(WikiDocument.objects.filter(updated_at__gte=since).values_list("pk", flat=True))
    pks |= set(
        WikiSection.objects.filter(updated_at__gte=since).values_list("document_id", flat=True)
    )
    companies = Company.objects.filter(updated_at__gte=since).values("pk")
    pks |= set(WikiDocument.objects.filter(company__in=companies).values_list("pk", flat=True))
    return pks


def post_changed_since(since):
    return set(Post.objects.filter(updated_at__gte=since).values_list("pk", flat=True))


def job_changed_since(since):
    return set(JobPosting.objects.filter(updated_at__gte=since).values_list("pk", flat=True))


SPECS = {
    "wiki": IndexSpec(
        kind="wiki",
        mappings={
            "properties": {
                "doc_type": {"type": "keyword"},
                "classroom_id": {"type": "integer"},
                "title": TEXT,
                "body": TEXT,
                "updated_at": {"type": "date"},
            }
        },
        fields=("title^3", "body"),
        highlight_fields=("body", "title"),
        queryset=wiki_queryset,
        to_document=wiki_document,
        changed_since=wiki_changed_since,
    ),
    "posts": IndexSpec(
        kind="posts",
        mappings={
            "properties": {
                "classroom_id": {"type": "integer"},
                "category": {"type": "keyword"},
                "title": TEXT,
                "body": TEXT,
                "tags": TEXT,
                "company_name": TEXT,
                "published_at": {"type": "date"},
            }
        },
        fields=("title^3", "tags^2", "company_name^2", "body"),
        highlight_fields=("body", "title"),
        queryset=post_queryset,
        to_document=post_document,
        changed_since=post_changed_since,
    ),
    "jobs": IndexSpec(
        kind="jobs",
        mappings={
            "properties": {
                "title": TEXT,
                "company_name": TEXT,
                "description": TEXT,
                "keywords": TEXT,
                "location": {"type": "keyword"},
                "deadline_at": {"type": "date"},
                "is_always_open": {"type": "boolean"},
                "posted_at": {"type": "date"},
            }
        },
        fields=("title^3", "company_name^2", "keywords^2", "description"),
        highlight_fields=("description", "title"),
        preview_field="description",
        queryset=job_queryset,
        to_document=job_document,
        changed_since=job_changed_since,
    ),
}

KINDS = tuple(SPECS)


def indexable_rows(kind):
    """재색인할 행 전부 (QuerySet)."""
    return SPECS[kind].queryset()


def load_indexable(kind, pk):
    """색인할 상태인 행 하나. 지워졌거나 숨겨졌으면 None (ES에서 지운다)."""
    return indexable_rows(kind).filter(pk=pk).first()


def to_document(kind, row):
    """DB 행 → ES 문서."""
    return SPECS[kind].to_document(row)
