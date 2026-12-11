from django.apps import AppConfig


class ChatConfig(AppConfig):
    """채팅 앱. 권한 변경을 열린 연결에 알리는 시그널을 연결한다."""

    name = "apps.chat"

    def ready(self):
        from apps.chat import signals  # noqa: F401
