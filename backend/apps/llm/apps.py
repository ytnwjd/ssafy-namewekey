"""LLM 앱 설정."""

from django.apps import AppConfig


class LlmConfig(AppConfig):
    """GMS 호출 클라이언트와 호출 기록(llm_usage_log)."""

    name = "apps.llm"
    verbose_name = "LLM"
