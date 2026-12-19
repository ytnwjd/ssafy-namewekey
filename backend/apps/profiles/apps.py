"""프로필 앱 설정."""

from django.apps import AppConfig


class ProfilesConfig(AppConfig):
    """시작할 때 계정 삭제 signal을 연결한다."""

    name = "apps.profiles"

    def ready(self):
        from apps.profiles import signals  # noqa: F401
