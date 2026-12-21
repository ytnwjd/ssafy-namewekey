"""시연 · 발표 마스킹.

settings.DEMO_MASKING을 켜면 시연 활용에 동의하지 않은 사용자(is_demo_consented=False)의
이름 · 프로필 사진 · GitHub 주소를 다른 사람이 보는 응답에서 가린다.
데이터는 바꾸지 않고 응답만 바꾼다. 내 정보(/users/me, 마이페이지)는 가리지 않는다.
"""

from django.conf import settings

from apps.accounts.models import User


def masking_enabled():
    """시연 마스킹이 켜져 있는지."""
    return bool(getattr(settings, "DEMO_MASKING", False))


def is_masked(user):
    """이 사용자를 가려야 하는지. 탈퇴 등으로 사용자가 없으면 가릴 것도 없다."""
    return masking_enabled() and user is not None and not user.is_demo_consented


def mask_name(name):
    """첫 글자만 남기고 나머지는 *로 바꾼다 (유수정 → 유**, 한 글자 이름도 *를 붙인다)."""
    name = (name or "").strip()
    if not name:
        return name
    return name[0] + "*" * max(len(name) - 1, 1)


def display_name(name, consented):
    """이름과 동의 여부만 있을 때 (annotate한 값 등) 보여 줄 이름."""
    if name is None or not masking_enabled() or consented:
        return name
    return mask_name(name)


def display_title(document):
    """개인 위키 제목은 주인 이름이라 주인을 가릴 때 같이 가린다."""
    if document.owner_id is not None and is_masked(document.owner):
        return mask_name(document.title)
    return document.title


class MaskedUserMixin:
    """사용자 ModelSerializer에 붙여 이름 · 사진 · GitHub 주소를 가린다."""

    def to_representation(self, instance):
        data = super().to_representation(instance)
        if isinstance(instance, User) and is_masked(instance):
            if "name" in data:
                data["name"] = mask_name(data["name"])
            if "profile_image" in data:
                data["profile_image"] = ""
            if "github_url" in data:
                data["github_url"] = ""
        return data
