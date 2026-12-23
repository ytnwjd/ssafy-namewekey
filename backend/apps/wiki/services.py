"""위키 문서를 만들고 고치는 함수."""

from django.db import transaction
from django.db.models import F, Max
from django.utils import timezone
from rest_framework.exceptions import NotFound

from apps.common.banned_words import check_banned_words
from apps.common.exceptions import BusinessError
from apps.wiki.models import WikiDocument, WikiRevision, WikiSection
from apps.wiki.permissions import (
    SUBSECTION_PARENT_KEYS,
    can_change_edit_scope,
    can_edit_section,
    can_hide_revision,
    can_manage_sections,
    is_personal_owner,
)
from apps.wiki.serializers import WikiChildSectionSerializer

# 개인 위키 기본 섹션 (template_key, 제목, 편집 권한). 템플릿 테이블 없이 코드에 둔다 (12/3 결정)
PERSONAL_SECTIONS = (
    (WikiSection.TemplateKey.PROFILE, "프로필", WikiSection.EditScope.CLASS),
    (WikiSection.TemplateKey.JOB_STATUS, "취준 현황", WikiSection.EditScope.OWNER),
    (WikiSection.TemplateKey.QUOTES, "어록", WikiSection.EditScope.CLASS),
    (WikiSection.TemplateKey.TMI, "TMI", WikiSection.EditScope.CLASS),
)

CREATED_SUMMARY = "개인 위키 생성"

# 기업 위키 기본 섹션 (template_key, 제목).
# 기업 위키는 반이 없어서 모두 "승인된 사용자 누구나" 고친다
COMPANY_SECTIONS = (
    ("overview", "기업 개요"),
    ("business", "사업 구조"),
    ("talent", "인재상"),
    ("hiring_process", "채용 프로세스"),
    ("interview", "면접 후기"),
    ("recent_issues", "최근 이슈"),
)

COMPANY_CREATED_SUMMARY = "기업 위키 생성"


@transaction.atomic
def create_personal_wiki(user):
    """사용자의 개인 위키와 기본 섹션 4개를 만든다.

    섹션마다 version 1 편집 이력을 같이 남긴다.
    이미 있으면 새로 만들지 않고 그 문서를 돌려준다.
    반이 없는 사용자(루트 관리자)는 만들지 않고 None을 돌려준다.
    """
    if user.classroom_id is None:
        return None

    document, created = WikiDocument.objects.get_or_create(
        owner=user,
        defaults={
            "doc_type": WikiDocument.DocType.PERSONAL,
            "title": user.name,
            "classroom_id": user.classroom_id,
        },
    )

    if not created:
        return document

    job_status = None
    for sort_order, (template_key, heading, edit_scope) in enumerate(PERSONAL_SECTIONS):
        section = WikiSection.objects.create(
            document=document,
            template_key=template_key,
            heading=heading,
            sort_order=sort_order,
            edit_scope=edit_scope,
            last_edited_by=user,
        )
        if template_key == WikiSection.TemplateKey.JOB_STATUS:
            job_status = section
        WikiRevision.objects.create(
            section=section,
            document=document,
            version=section.version,
            heading=heading,
            body=section.body,
            editor=user,
            summary=CREATED_SUMMARY,
        )

    # 가입할 때 고른 보유 기술도 취준 현황 아래 하위 섹션으로 시작한다
    skill_names = list(
        user.user_skills.order_by("-level", "skill__name").values_list("skill__name", flat=True)
    )
    # 막 만든 문서라 편집 수 · 최근 편집 시각은 건드리지 않는다
    _add_skill_children(user, document, job_status, skill_names, touch=False)
    return document


@transaction.atomic
def create_company_wiki(company, user=None, bodies=None):
    """기업 위키와 기본 섹션 6개를 만든다. 섹션마다 version 1 편집 이력을 같이 남긴다.

    이미 있으면 새로 만들지 않고 그 문서를 돌려준다.
    user는 기업을 추가한 사람이다. 시드 기업처럼 처음 열 때 만들면 None (편집자 없음).
    bodies는 {template_key: 본문}. 시드 기업의 기본 내용을 version 1에 바로 넣는다.
    """
    bodies = bodies or {}
    document, created = WikiDocument.objects.get_or_create(
        company=company,
        defaults={"doc_type": WikiDocument.DocType.COMPANY, "title": company.name},
    )

    if not created:
        return document

    for sort_order, (template_key, heading) in enumerate(COMPANY_SECTIONS):
        section = WikiSection.objects.create(
            document=document,
            template_key=template_key,
            heading=heading,
            sort_order=sort_order,
            edit_scope=WikiSection.EditScope.ALL,
            body=bodies.get(template_key, ""),
            last_edited_by=user,
        )
        WikiRevision.objects.create(
            section=section,
            document=document,
            version=section.version,
            heading=heading,
            body=section.body,
            editor=user,
            summary=COMPANY_CREATED_SUMMARY,
        )

    return document


@transaction.atomic
def seed_company_wiki(company, bodies, dry_run=False):
    """시드 기업 위키에 기본 내용을 넣는다. 넣은(넣을) 섹션 key 목록을 돌려준다.

    위키가 없으면 내용을 넣어 만든다. 있으면 아무도 고치지 않은 빈 섹션(version 1, 본문 없음)만
    채운다. 편집으로 치지 않으므로 version · 편집 수는 그대로 두고,
    version 1 이력의 본문을 같이 바꾼다.
    """
    document = WikiDocument.objects.filter(company=company).first()

    if document is None:
        if not dry_run:
            create_company_wiki(company, bodies=bodies)
        return [key for key, _ in COMPANY_SECTIONS if bodies.get(key)]

    sections = (
        WikiSection.objects.select_for_update()
        .filter(document=document, template_key__in=bodies, version=1, body="")
        .order_by("sort_order")
    )
    filled = []

    for section in sections:
        body = bodies[section.template_key]

        if not body:
            continue

        filled.append(section.template_key)

        if not dry_run:
            section.body = body
            section.save(update_fields=["body", "updated_at"])
            WikiRevision.objects.filter(section=section, version=1).update(body=body)

    return filled


SECTION_FORBIDDEN = "WIKI_SECTION_FORBIDDEN"


@transaction.atomic
def update_section(user, document, section_id, data):
    """섹션을 고친다. 고친 섹션을 돌려준다.

    - 문서 → 섹션 순서로 잠가서 같은 version으로 두 명이 저장해도 한 명만 성공한다.
      하위 섹션 추가 · 삭제 · 순서 변경도 같은 순서로 잠가 서로 교착되지 않는다.
    - 숨긴 섹션과 숨긴 상위 섹션 아래의 하위 섹션은 고칠 수 없다.
    - 제목 · 본문이 바뀌면 version+1, 편집 이력 저장, 문서 edit_count+1.
    - 제목 · 본문 · 편집 요약에 금칙어가 있으면 400 BANNED_WORD_INCLUDED (문서 주인의 반 기준).
    - 편집 권한만 바뀌어도 version+1 (다른 탭의 이전 요청이 권한을 되돌리지 못하게).
      편집 이력 · edit_count는 남기지 않아 이력의 version은 건너뛸 수 있다.
    - 아무것도 안 바뀌면 저장하지 않는다.
    """
    # 섹션보다 문서를 먼저 잠근다. 섹션만 잠그고 나중에 문서(edit_count)를 고치면, 문서를 먼저
    # 잠그는 구조 변경과 서로를 기다리는 교착이 생긴다 (tests/test_concurrency.py)
    _lock_document(document)
    section = (
        WikiSection.objects.select_for_update().filter(document=document, pk=section_id).first()
    )
    if section is None:
        raise NotFound()

    # 상위 섹션을 숨기면 조회 응답에서 하위 섹션도 빠지므로 편집도 같이 막는다
    parent_hidden = (
        section.parent_id is not None
        and WikiSection.objects.filter(pk=section.parent_id, is_hidden=True).exists()
    )
    if section.is_hidden or parent_hidden:
        raise BusinessError(SECTION_FORBIDDEN, "숨긴 섹션은 고칠 수 없어요.", 403)
    if not can_edit_section(user, document, section):
        raise BusinessError(SECTION_FORBIDDEN, "이 섹션을 고칠 권한이 없어요.", 403)

    edit_scope = data.get("edit_scope", section.edit_scope)
    if edit_scope != section.edit_scope and not can_change_edit_scope(user, document):
        raise BusinessError(SECTION_FORBIDDEN, "편집 권한은 문서 주인만 바꿀 수 있어요.", 403)

    # 화면이 가진 version이 최신이 아니면 그사이 내용이나 편집 권한이 바뀐 것이다
    if data["version"] != section.version:
        raise BusinessError(
            "WIKI_EDIT_CONFLICT",
            "그사이 다른 사람이 이 섹션을 고쳤어요. 최신 내용을 확인해 주세요.",
            409,
            details={"section": section_payload(user, document, section)},
        )

    heading = data["heading"].strip()
    content_changed = heading != section.heading or data["body"] != section.body
    scope_changed = edit_scope != section.edit_scope

    if not (content_changed or scope_changed):
        return section

    summary = data.get("summary", "").strip()
    if content_changed:
        # 기업 위키는 반이 없어 모든 반 금칙어만 본다
        classroom_id = document.owner.classroom_id if document.owner_id else None
        check_banned_words(heading, data["body"], summary, classroom_id=classroom_id)

    section.edit_scope = edit_scope
    # 권한만 바뀌어도 version을 올려야 다른 탭의 이전 요청이 409로 막힌다
    section.version += 1
    if content_changed:
        section.heading = heading
        section.body = data["body"]
        section.last_edited_by = user
    section.save()

    # 편집 이력 · edit_count는 내용이 바뀐 경우에만 남긴다
    if content_changed:
        WikiRevision.objects.create(
            section=section,
            document=document,
            version=section.version,
            heading=section.heading,
            body=section.body,
            editor=user,
            summary=summary,
        )
        WikiDocument.objects.filter(pk=document.pk).update(
            edit_count=F("edit_count") + 1, updated_at=timezone.now()
        )

    return section


def section_payload(user, document, section):
    """응답 · 충돌 안내에 쓰는 섹션 모양 (조회 API의 하위 섹션 모양)."""
    context = {"user": user, "document": document}
    return WikiChildSectionSerializer(section, context=context).data


# 개인 위키 하위 섹션은 취준 현황 아래에만 둔다 (permissions.SUBSECTION_PARENT_KEYS).
# 기능 명세: AI 자소서 재료로 쓰려고 취준 내용을 구조화. 기업 위키는 기본 섹션 어디에나 둔다
# 한 상위 섹션 아래 하위 섹션 최대 개수 (문서가 끝없이 길어지지 않게).
# 보유 기술(최대 30개)마다 하위 섹션이 생기므로, 기술을 다 채워도 직접 만들 자리가 남게 40개
SUBSECTION_LIMIT = 40
ADDED_SUMMARY = "하위 섹션 추가"


def _lock_document(document):
    """문서 행을 잠근다. 섹션 편집과 하위 섹션 추가 · 삭제 · 순서 변경이 한 번에 하나씩 일어난다.

    잠그는 순서는 항상 문서 → 섹션 → 편집 이력이다.
    """
    WikiDocument.objects.select_for_update().filter(pk=document.pk).first()


def _is_company(document):
    return document.doc_type == WikiDocument.DocType.COMPANY


def _check_manage(user, document):
    if can_manage_sections(user, document):
        return
    if _is_company(document):
        message = "기업 위키의 하위 섹션은 관리자만 지우거나 옮길 수 있어요."
    else:
        message = "하위 섹션은 문서 주인만 바꿀 수 있어요."
    raise BusinessError(SECTION_FORBIDDEN, message, 403)


def _touch_document(document):
    """편집 수 +1, 최근 편집 시각 갱신 (문서 헤더의 마지막 고침 시각)."""
    WikiDocument.objects.filter(pk=document.pk).update(
        edit_count=F("edit_count") + 1, updated_at=timezone.now()
    )


@transaction.atomic
def add_subsection(user, document, data):
    """상위 섹션 아래에 하위 섹션을 추가한다. 만든 섹션을 돌려준다.

    - 개인 위키: 주인만, 취준 현황 아래에. 기업 위키: 누구나, 기본 섹션 아래에.
    - 편집 권한은 상위 섹션 것으로 시작한다.
    - 맨 뒤에 붙고, 편집 이력 version 1을 남긴다. 금칙어가 있으면 400.
    """
    is_company = _is_company(document)
    if not is_company and not is_personal_owner(user, document):
        raise BusinessError(SECTION_FORBIDDEN, "하위 섹션은 문서 주인만 바꿀 수 있어요.", 403)
    _lock_document(document)

    parent = document.sections.filter(pk=data["parent_id"], parent__isnull=True).first()
    if parent is None:
        raise NotFound()
    if not is_company and parent.template_key not in SUBSECTION_PARENT_KEYS:
        raise BusinessError(
            "WIKI_SECTION_INVALID", "하위 섹션은 취준 현황 아래에만 추가할 수 있어요.", 400
        )
    if parent.is_hidden:
        raise BusinessError(SECTION_FORBIDDEN, "숨긴 섹션에는 하위 섹션을 추가할 수 없어요.", 403)

    children = parent.children.all()
    if children.count() >= SUBSECTION_LIMIT:
        raise BusinessError(
            "WIKI_SUBSECTION_LIMIT",
            f"하위 섹션은 {SUBSECTION_LIMIT}개까지 만들 수 있어요.",
            400,
        )

    heading = data["heading"].strip()
    summary = data.get("summary", "").strip()
    check_banned_words(heading, data["body"], summary, classroom_id=user.classroom_id)

    last_order = children.aggregate(last=Max("sort_order"))["last"]
    section = WikiSection.objects.create(
        document=document,
        parent=parent,
        heading=heading,
        body=data["body"],
        sort_order=0 if last_order is None else last_order + 1,
        edit_scope=parent.edit_scope,
        last_edited_by=user,
    )
    WikiRevision.objects.create(
        section=section,
        document=document,
        version=section.version,
        heading=section.heading,
        body=section.body,
        editor=user,
        summary=summary or ADDED_SUMMARY,
    )
    _touch_document(document)
    return section


@transaction.atomic
def delete_subsection(user, document, section_id):
    """사용자가 추가한 섹션을 편집 이력과 함께 지운다.

    기본 섹션(template_key가 있음)과 관리자가 숨긴 섹션 · 그 아래 섹션은 지울 수 없다.
    """
    _check_manage(user, document)
    _lock_document(document)

    section = document.sections.select_related("parent").filter(pk=section_id).first()
    if section is None:
        raise NotFound()
    if section.template_key:
        raise BusinessError("WIKI_SECTION_UNDELETABLE", "기본 섹션은 지울 수 없어요.", 400)
    # 관리자가 숨긴 내용을 주인이 지워 없애지 못하게 한다
    if section.is_hidden or (section.parent is not None and section.parent.is_hidden):
        raise BusinessError(SECTION_FORBIDDEN, "숨긴 섹션은 지울 수 없어요.", 403)

    # 편집 이력은 cascade로 같이 지워진다
    section.delete()


@transaction.atomic
def reorder_subsections(user, document, section_ids):
    """한 상위 섹션 아래 하위 섹션의 순서를 바꾼다. 바뀐 하위 섹션 목록을 돌려준다.

    section_ids는 그 상위 섹션의 하위 섹션 전부여야 한다. 그사이 추가 · 삭제돼 목록이
    다르면 400 WIKI_SECTION_ORDER_INVALID (화면은 다시 불러온다).
    기본 섹션의 순서는 바꾸지 않는다.
    """
    _check_manage(user, document)
    _lock_document(document)

    invalid = BusinessError(
        "WIKI_SECTION_ORDER_INVALID",
        "하위 섹션 목록이 바뀌었어요. 새로고침한 뒤 다시 시도해 주세요.",
        400,
    )
    sections = list(
        document.sections.select_related("parent", "last_edited_by").filter(pk__in=section_ids)
    )
    parent_ids = {section.parent_id for section in sections}
    if len(sections) != len(section_ids) or len(parent_ids) != 1 or None in parent_ids:
        raise invalid

    parent = sections[0].parent
    if parent.is_hidden:
        raise BusinessError(SECTION_FORBIDDEN, "숨긴 섹션은 바꿀 수 없어요.", 403)
    if set(parent.children.values_list("pk", flat=True)) != set(section_ids):
        raise invalid

    by_id = {section.pk: section for section in sections}
    ordered = [by_id[section_id] for section_id in section_ids]
    for sort_order, section in enumerate(ordered):
        section.sort_order = sort_order
    # 순서는 내용이 아니라 version · 편집 이력을 바꾸지 않는다
    WikiSection.objects.bulk_update(ordered, ["sort_order"])
    return ordered


@transaction.atomic
def hide_revision(user, document, revision_id):
    """편집 이력의 버전 하나를 숨긴다. 숨긴 버전을 돌려준다 (이미 숨겼으면 그대로).

    - 개인 위키는 주인, 기업 위키는 루트.
    - 섹션의 최신 버전은 지금 본문과 같아서 숨겨도 가려지지 않으니 409 WIKI_REVISION_LATEST.
    - 숨긴 상위 섹션 아래 버전은 이력에서도 안 보이므로 404.
    """
    if not can_hide_revision(user, document):
        raise BusinessError("WIKI_REVISION_FORBIDDEN", "버전을 숨길 권한이 없어요.", 403)

    revision = (
        WikiRevision.objects.filter(document=document, pk=revision_id)
        .exclude(section__parent__is_hidden=True)
        .first()
    )
    if revision is None:
        raise NotFound()

    # 섹션을 잠가 그사이 새 버전이 저장되는 것과 순서를 맞춘다 (update_section도 섹션을 잠근다)
    WikiSection.objects.select_for_update().filter(pk=revision.section_id).first()
    revision = WikiRevision.objects.select_for_update().get(pk=revision.pk)
    if revision.is_hidden:
        return revision

    latest = WikiRevision.objects.filter(section_id=revision.section_id).aggregate(
        latest=Max("version")
    )["latest"]
    if revision.version == latest:
        raise BusinessError(
            "WIKI_REVISION_LATEST",
            "가장 최근 버전은 숨길 수 없어요. 섹션 내용을 고친 뒤 숨겨 주세요.",
            409,
        )

    revision.is_hidden = True
    revision.hidden_by = user
    revision.save(update_fields=["is_hidden", "hidden_by"])
    return revision


SKILL_ADDED_SUMMARY = "보유 기술 추가"


@transaction.atomic
def add_skill_subsections(user, skill_names):
    """보유 기술마다 내 개인 위키의 취준 현황 아래 하위 섹션을 만든다. 만든 섹션 목록을 돌려준다.

    - 같은 제목(대소문자 무시)의 하위 섹션이 이미 있으면 만들지 않는다 (기술을 지웠다 다시 추가해도
      전에 쓴 내용이 그대로 이어진다).
    - 하위 섹션 한도에 닿으면 남은 기술은 만들지 않는다 (기술 추가 자체는 막지 않는다).
    - 위키가 없거나(승인 전 · 루트) 취준 현황이 숨겨져 있으면 아무것도 하지 않는다.
    """
    document = WikiDocument.objects.filter(
        owner=user, doc_type=WikiDocument.DocType.PERSONAL, deleted_at__isnull=True
    ).first()
    if document is None:
        return []

    _lock_document(document)
    parent = document.sections.filter(
        template_key=WikiSection.TemplateKey.JOB_STATUS, parent__isnull=True
    ).first()
    if parent is None or parent.is_hidden:
        return []
    return _add_skill_children(user, document, parent, skill_names)


def _add_skill_children(user, document, parent, skill_names, touch=True):
    """parent 아래에 기술 이름으로 빈 하위 섹션을 붙인다. 문서를 잠근 뒤 부른다."""
    children = parent.children.all()
    # 제목 중복 검사용. 같은 제목이 여러 개일 수 있어 개수는 따로 센다
    existing = {heading.casefold() for heading in children.values_list("heading", flat=True)}
    room = SUBSECTION_LIMIT - children.count()
    last_order = children.aggregate(last=Max("sort_order"))["last"]
    next_order = 0 if last_order is None else last_order + 1

    created = []
    for name in skill_names:
        if room <= 0:
            break
        if name.casefold() in existing:
            continue
        existing.add(name.casefold())
        section = WikiSection.objects.create(
            document=document,
            parent=parent,
            heading=name,
            sort_order=next_order,
            edit_scope=parent.edit_scope,
            last_edited_by=user,
        )
        WikiRevision.objects.create(
            section=section,
            document=document,
            version=section.version,
            heading=section.heading,
            body=section.body,
            editor=user,
            summary=SKILL_ADDED_SUMMARY,
        )
        created.append(section)
        next_order += 1
        room -= 1

    if created and touch:
        _touch_document(document)
    return created
