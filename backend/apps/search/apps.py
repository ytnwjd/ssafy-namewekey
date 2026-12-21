from django.apps import AppConfig


class SearchConfig(AppConfig):
    """통합 검색 앱. 위키 · 자료 · 공고가 바뀌면 ES에 반영하는 시그널을 연결한다."""

    name = "apps.search"

    def ready(self):
        from apps.search import signals  # noqa: F401
