"""AI 자소서 재료 모으기.

재료
- 내 위키 섹션: 본인 개인 위키만, 숨긴 섹션 · 숨긴 섹션 아래는 빼고.
  어록 · TMI(반 친구가 쓰는 섹션)와 그 아래는 기본 선택 해제.
- 보유 기술: 마이페이지 보유 기술.
- 희망 직군: 마이페이지 희망 직군 (1~3지망). 공고가 없을 때 '지원 직무'의 기준.
- 기업 위키 섹션: 숨긴 섹션 · 숨긴 섹션 아래는 빼고.
- 지원 공고: 이 기업 공고 중 내가 스크랩한 것. 공고 요구 스킬을 재료로 쓸 수 있다.
"""

from rest_framework.exceptions import NotFound

from apps.common.permissions import MAX_BIGINT, is_root
from apps.companies.models import Company
from apps.jobs.models import JobPosting, JobPostingSkill
from apps.profiles.models import UserDesiredRole, UserSkill
from apps.wiki.models import WikiDocument, WikiSection

# 반 친구가 쓰는 섹션. 내 경험이 아니라서 기본으로 고르지 않는다
FRIEND_SECTION_KEYS = (WikiSection.TemplateKey.QUOTES, WikiSection.TemplateKey.TMI)


def visible_company(user, company_id):
    """볼 수 있는 기업. 없거나 숨긴 기업(루트 제외)이면 404."""
    if company_id is None or company_id > MAX_BIGINT:
        raise NotFound("기업을 찾을 수 없어요.")
    companies = Company.objects.all() if is_root(user) else Company.objects.filter(is_hidden=False)
    company = companies.filter(pk=company_id).first()
    if company is None:
        raise NotFound("기업을 찾을 수 없어요.")
    return company


def ordered_sections(document):
    """숨기지 않은 섹션을 화면 순서대로 (상위 섹션 뒤에 하위 섹션)."""
    if document is None:
        return []
    sections = list(
        WikiSection.objects.filter(document=document, is_hidden=False).order_by("sort_order", "id")
    )
    tops = [section for section in sections if section.parent_id is None]
    top_ids = {section.id for section in tops}
    children = {}
    for section in sections:
        # 상위 섹션이 숨겨졌으면 tops에 없어서 같이 빠진다
        if section.parent_id in top_ids:
            children.setdefault(section.parent_id, []).append(section)

    ordered = []
    for top in tops:
        ordered.append(top)
        ordered.extend(children.get(top.id, []))
    return ordered


def personal_document(user):
    """내 개인 위키. 승인 전 · 루트처럼 없으면 None."""
    return WikiDocument.objects.filter(
        owner=user, doc_type=WikiDocument.DocType.PERSONAL, deleted_at__isnull=True
    ).first()


def company_document(company):
    """기업 위키. 지운 문서면 None."""
    return WikiDocument.objects.filter(
        company=company, doc_type=WikiDocument.DocType.COMPANY, deleted_at__isnull=True
    ).first()


def my_wiki_sections(user):
    """내 위키 섹션 목록과 섹션별 기본 선택 여부."""
    sections = ordered_sections(personal_document(user))
    friend_ids = {s.id for s in sections if s.template_key in FRIEND_SECTION_KEYS}
    return [
        (section, bool(section.body.strip()) and not ({section.id, section.parent_id} & friend_ids))
        for section in sections
    ]


def company_wiki_sections(company):
    """기업 위키 섹션 목록과 섹션별 기본 선택 여부 (내용이 있으면 선택)."""
    sections = ordered_sections(company_document(company))
    return [(section, bool(section.body.strip())) for section in sections]


def my_skills(user):
    """보유 기술. 숙련도가 높은 것부터."""
    return list(
        UserSkill.objects.filter(user=user)
        .select_related("skill")
        .order_by("-level", "skill__name")
    )


def desired_role_names(user):
    """희망 직군 이름, 지망 순서대로."""
    return list(
        UserDesiredRole.objects.filter(user=user)
        .order_by("priority")
        .values_list("job_role__name", flat=True)
    )


def scrapped_postings(user, company):
    """이 기업 공고 중 내가 스크랩한 것. 마감이 가까운 것부터 (상시 · 마감 없음은 뒤로)."""
    return list(
        JobPosting.objects.filter(company=company, scraps__user=user)
        .order_by("deadline_at", "-posted_at", "-id")
        .distinct()
    )


def posting_skills(postings):
    """{공고 id: [Skill, ...]}."""
    result = {posting.id: [] for posting in postings}
    rows = (
        JobPostingSkill.objects.filter(job_posting__in=postings)
        .select_related("skill")
        .order_by("skill__name")
    )
    for row in rows:
        result[row.job_posting_id].append(row.skill)
    return result
