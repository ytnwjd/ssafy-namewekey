"""위키 문서를 만드는 함수."""

from django.db import transaction

from apps.wiki.models import WikiDocument, WikiRevision, WikiSection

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
