"""자료 글을 볼 · 고칠 · 지울 수 있는지.

조회
- 같은 반 사용자 (루트는 모든 반)
- 임시 저장 글은 작성자만
- 숨긴 글은 작성자와 관리자(그 반 반장 · 루트)만
- 삭제한 글은 아무도
- 볼 수 없으면 404 (다른 반 글이 있다는 것도 알리지 않는다)

수정: 작성자만 (숨긴 글은 작성자도 못 고친다)
삭제: 작성자 · 그 반 반장 · 루트
"""

from apps.common.permissions import is_root


def is_author(user, post):
    """글쓴이인지. 탈퇴한 작성자의 글은 누구의 글도 아니다."""
    return post.author_id is not None and post.author_id == user.pk


def is_class_admin(user, post):
    """이 글의 반을 관리하는 사람인지 (그 반 반장 · 루트)."""
    if is_root(user):
        return True
    return user.role == user.Role.LEADER and user.classroom_id == post.classroom_id


def can_view_post(user, post):
    """승인된 사용자가 이 글을 볼 수 있는지."""
    if post.deleted_at is not None:
        return False

    if post.status == post.Status.DRAFT:
        return is_author(user, post)

    if post.is_hidden and not (is_author(user, post) or is_class_admin(user, post)):
        return False

    if is_root(user):
        return True
    return user.classroom_id is not None and post.classroom_id == user.classroom_id


def can_edit_post(user, post):
    """고칠 수 있는지. 볼 수 있다고 가정한다."""
    return is_author(user, post) and not post.is_hidden


def can_delete_post(user, post):
    """지울 수 있는지. 볼 수 있다고 가정한다."""
    return is_author(user, post) or is_class_admin(user, post)
