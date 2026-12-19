"""위키 문서를 볼 수 있는지 · 섹션을 고칠 수 있는지.

조회
- 개인 위키: 같은 반 사용자와 루트
- 기업 위키: 승인된 사용자 누구나 (숨긴 기업의 위키는 루트만)
- 숨긴 문서: 문서 주인과 루트만
- 반이 없는 사용자는 개인 위키를 볼 수 없다 (반 없는 문서끼리 같은 반으로 보지 않게)
- 볼 수 없으면 404 (다른 반 문서가 있다는 것도 알리지 않는다)

편집 (섹션의 edit_scope)
- owner: 문서 주인
- class: 문서와 같은 반 사용자
- all: 승인된 사용자 누구나
- 숨긴 섹션은 아무도 고칠 수 없다

편집 권한 변경: 개인 위키 주인만, owner · class 중에서 (다른 반은 볼 수 없으니 all은 쓰지 않는다)

하위 섹션 추가
- 개인 위키: 주인만, 취준 현황 아래에
- 기업 위키: 승인된 사용자 누구나, 기본 섹션 아래에
하위 섹션 삭제 · 순서 변경: 개인 위키는 주인, 기업 위키는 루트 (남이 쓴 섹션을 지우지 못하게)

버전 숨김: 개인 위키는 주인, 기업 위키는 루트
"""

from apps.common.permissions import is_root
from apps.wiki.models import WikiDocument, WikiSection

# 개인 위키에서 하위 섹션을 둘 수 있는 상위 섹션
SUBSECTION_PARENT_KEYS = (WikiSection.TemplateKey.JOB_STATUS,)


def can_view_document(user, document):
    """승인된 사용자가 이 문서를 볼 수 있는지."""
    if document.deleted_at is not None:
        return False

    is_owner = document.owner_id is not None and document.owner_id == user.pk
    if document.is_hidden and not (is_owner or is_root(user)):
        return False

    if document.doc_type == WikiDocument.DocType.COMPANY:
        return is_root(user) or not document.company.is_hidden

    if is_root(user):
        return True
    return user.classroom_id is not None and document.classroom_id == user.classroom_id


def can_edit_section(user, document, section):
    """승인된 사용자가 이 섹션을 고칠 수 있는지. 문서를 볼 수 있다고 가정한다."""
    if section.is_hidden:
        return False

    scope = section.edit_scope

    if scope == WikiSection.EditScope.OWNER:
        return document.owner_id is not None and document.owner_id == user.pk
    if scope == WikiSection.EditScope.CLASS:
        return user.classroom_id is not None and document.classroom_id == user.classroom_id

    return scope == WikiSection.EditScope.ALL


def is_personal_owner(user, document):
    """개인 위키의 주인인지."""
    return (
        document.doc_type == WikiDocument.DocType.PERSONAL
        and document.owner_id is not None
        and document.owner_id == user.pk
    )


def can_change_edit_scope(user, document):
    """편집 권한을 바꿀 수 있는지. 개인 위키 주인만 (기업 위키는 all 고정)."""
    return is_personal_owner(user, document)


def can_add_subsection(user, document, parent):
    """이 상위 섹션 아래에 하위 섹션을 추가할 수 있는지. 숨긴 섹션 아래에는 안 된다."""
    if parent.parent_id is not None or parent.is_hidden:
        return False
    if document.doc_type == WikiDocument.DocType.COMPANY:
        return True
    return is_personal_owner(user, document) and parent.template_key in SUBSECTION_PARENT_KEYS


def can_manage_sections(user, document):
    """하위 섹션을 삭제 · 순서 변경할 수 있는지. 개인 위키는 주인, 기업 위키는 루트."""
    if document.doc_type == WikiDocument.DocType.COMPANY:
        return is_root(user)
    return is_personal_owner(user, document)


def can_hide_revision(user, document):
    """편집 이력의 버전을 숨길 수 있는지. 개인 위키는 주인, 기업 위키는 루트."""
    if document.doc_type == WikiDocument.DocType.COMPANY:
        return is_root(user)
    return is_personal_owner(user, document)
