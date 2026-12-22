from django.apps import AppConfig


class WikiConfig(AppConfig):
    """위키 앱. 사용자 이름이 바뀌면 개인 위키 제목을 맞추는 시그널을 연결한다."""

    name = "apps.wiki"

    def ready(self):
        from apps.wiki import signals  # noqa: F401
