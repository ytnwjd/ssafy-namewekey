"""공통 권한.

- IsApproved: 기본값. 승인된 사용자
- IsClassLeader: 반 관리자 이상 (반장은 자기 반만, 루트는 모든 반)
- IsRootAdmin: 루트 관리자
- ClassScopedMixin: 목록 · 상세의 조회 범위를 반으로 제한 (다른 반은 404)
"""

from rest_framework.exceptions import NotFound, ValidationError
from rest_framework.permissions import BasePermission

from apps.common.exceptions import AccountNotApproved

MAX_BIGINT = 2**63 - 1


def is_root(user):
    """루트 관리자인지."""
    return user.role == user.Role.ROOT


class IsApproved(BasePermission):
    """승인된 사용자. 미로그인은 401, 승인 대기 · 거절은 403 ACCOUNT_NOT_APPROVED."""

    def has_permission(self, request, view):
        """로그인과 승인 여부를 검사한다."""
        user = request.user
        if not user or not user.is_authenticated:
            return False
        if user.status != user.Status.APPROVED:
            raise AccountNotApproved()
        return True


class IsRootAdmin(IsApproved):
    """루트 관리자."""

    def has_permission(self, request, view):
        """승인된 루트 관리자인지 검사한다."""
        return super().has_permission(request, view) and is_root(request.user)


class IsClassLeader(IsApproved):
    """반 관리자 이상. 객체는 classroom_id를 가져야 한다."""

    def has_permission(self, request, view):
        """루트이거나, 반이 있는 반장인지 검사한다."""
        if not super().has_permission(request, view):
            return False
        user = request.user
        is_leader = user.role == user.Role.LEADER and user.classroom_id is not None
        return is_root(user) or is_leader

    def has_object_permission(self, request, view, obj):
        """반장은 자기 반 객체만. 반이 없는 전체 대상(전체 공지 등)은 루트만 다룬다."""
        user = request.user
        if is_root(user):
            return True
        if obj.classroom_id is None:
            return False
        if obj.classroom_id != user.classroom_id:
            raise NotFound()  # 다른 반 데이터는 있다는 것도 알리지 않는다
        return True


class ClassScopedMixin:
    """조회 범위를 반으로 제한하는 view mixin. 루트는 ?class_id=로 반을 고를 수 있다.

    반이 다른 테이블에 있으면 class_scope_field = "room__classroom"처럼 경로를 바꾼다.
    """

    class_scope_field = "classroom"

    def get_queryset(self):
        """사용자가 볼 수 있는 반의 데이터만 남긴다."""
        queryset = super().get_queryset()
        if getattr(self, "swagger_fake_view", False):
            return queryset.none()
        user = self.request.user
        class_id = self._get_class_id_param() if is_root(user) else user.classroom_id
        if class_id is None:
            return queryset if is_root(user) else queryset.none()
        return queryset.filter(**{f"{self.class_scope_field}_id": class_id})

    def _get_class_id_param(self):
        """루트가 고른 ?class_id= 값을 읽는다. 없으면 None, 형식이 틀리면 400."""
        value = self.request.query_params.get("class_id")
        if not value:
            return None
        if not value.isascii() or not value.isdecimal() or not 0 < len(value) <= 19:
            raise ValidationError({"class_id": ["올바른 반 id가 아니에요."]})
        return min(int(value), MAX_BIGINT)
