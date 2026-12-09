"""위키 문서를 만들고 고치는 함수."""

from django.db import transaction
from django.db.models import F
from django.utils import timezone
from rest_framework.exceptions import NotFound

from apps.common.banned_words import check_banned_words
from apps.common.exceptions import BusinessError
from apps.wiki.models import WikiDocument, WikiRevision, WikiSection
from apps.wiki.permissions import can_change_edit_scope, can_edit_section
from apps.wiki.serializers import WikiChildSectionSerializer

# 개인 위키 기본 섹션 (template_key, 제목, 편집 권한). 템플릿 테이블 없이 코드에 둔다 (12/3 결정)
PERSONAL_SECTIONS = (
    (WikiSection.TemplateKey.PROFILE, "프로필", WikiSection.EditScope.CLASS),
    (WikiSection.TemplateKey.JOB_STATUS, "취준 현황", WikiSection.EditScope.OWNER),
    (WikiSection.TemplateKey.QUOTES, "어록", WikiSection.EditScope.CLASS),
    (WikiSection.TemplateKey.TMI, "TMI", WikiSection.EditScope.CLASS),
)

CREATED_SUMMARY = "개인 위키 생성"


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

    for sort_order, (template_key, heading, edit_scope) in enumerate(PERSONAL_SECTIONS):
        section = WikiSection.objects.create(
            document=document,
            template_key=template_key,
            heading=heading,
            sort_order=sort_order,
            edit_scope=edit_scope,
            last_edited_by=user,
        )
        WikiRevision.objects.create(
            section=section,
            document=document,
            version=section.version,
            heading=heading,
            body=section.body,
            editor=user,
            summary=CREATED_SUMMARY,
        )

    return document


SECTION_FORBIDDEN = "WIKI_SECTION_FORBIDDEN"


@transaction.atomic
def update_section(user, document, section_id, data):
    """섹션을 고친다. 고친 섹션을 돌려준다.

    - 섹션 행을 잠가서 같은 version으로 두 명이 저장해도 한 명만 성공한다.
    - 숨긴 섹션과 숨긴 상위 섹션 아래의 하위 섹션은 고칠 수 없다.
    - 제목 · 본문이 바뀌면 version+1, 편집 이력 저장, 문서 edit_count+1.
    - 제목 · 본문 · 편집 요약에 금칙어가 있으면 400 BANNED_WORD_INCLUDED (문서 주인의 반 기준).
    - 편집 권한만 바뀌어도 version+1 (다른 탭의 이전 요청이 권한을 되돌리지 못하게).
      편집 이력 · edit_count는 남기지 않아 이력의 version은 건너뛸 수 있다.
    - 아무것도 안 바뀌면 저장하지 않는다.
    """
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
