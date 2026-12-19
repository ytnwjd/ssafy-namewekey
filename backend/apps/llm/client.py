"""GMS(OpenAI 호환) 채팅 호출.

패키지를 늘리지 않으려고 표준 라이브러리 urllib로 부른다.
응답은 JSON 객체만 받는다 (response_format json_object).
"""

import json
import logging
import time
import urllib.error
import urllib.request
from dataclasses import dataclass

from django.conf import settings

logger = logging.getLogger(__name__)


class LlmError(Exception):
    """LLM을 쓸 수 없거나 응답이 이상하다. status는 llm_usage_log.status(failed · timeout)."""

    def __init__(self, error_code, status="failed", latency_ms=0):
        super().__init__(error_code)
        self.error_code = error_code
        self.status = status
        self.latency_ms = latency_ms


@dataclass
class ChatResult:
    """채팅 응답. content는 모델이 돌려준 JSON 객체."""

    content: dict
    model: str
    prompt_tokens: int
    completion_tokens: int
    latency_ms: int


def chat_model():
    """지금 설정된 채팅 모델 이름."""
    return settings.GMS_CHAT_MODEL


def chat_json(messages, *, max_tokens):
    """메시지를 보내고 JSON 객체 응답을 받는다. 실패하면 LlmError."""
    if not settings.GMS_API_KEY:
        raise LlmError("LLM_NOT_CONFIGURED")

    body = json.dumps(
        {
            "model": chat_model(),
            "messages": messages,
            "max_completion_tokens": max_tokens,
            "response_format": {"type": "json_object"},
        }
    ).encode()
    request = urllib.request.Request(
        f"{settings.GMS_BASE_URL.rstrip('/')}/chat/completions",
        data=body,
        headers={
            "Authorization": f"Bearer {settings.GMS_API_KEY}",
            "Content-Type": "application/json",
        },
        method="POST",
    )

    started = time.monotonic()

    def elapsed():
        return int((time.monotonic() - started) * 1000)

    try:
        with urllib.request.urlopen(request, timeout=settings.GMS_TIMEOUT) as response:
            payload = json.loads(response.read())
    except urllib.error.HTTPError as error:
        # 응답 본문에 프롬프트 일부가 섞일 수 있어 상태 코드만 남긴다
        logger.warning("GMS 호출 실패: HTTP %s", error.code)
        raise LlmError(f"LLM_HTTP_{error.code}", latency_ms=elapsed()) from None
    except TimeoutError:
        logger.warning("GMS 호출 시간 초과")
        raise LlmError("LLM_TIMEOUT", status="timeout", latency_ms=elapsed()) from None
    except urllib.error.URLError as error:
        if isinstance(error.reason, TimeoutError):
            logger.warning("GMS 호출 시간 초과")
            raise LlmError("LLM_TIMEOUT", status="timeout", latency_ms=elapsed()) from None
        logger.warning("GMS 연결 실패: %s", type(error.reason).__name__)
        raise LlmError("LLM_CONNECTION", latency_ms=elapsed()) from None
    except (ValueError, OSError):
        logger.warning("GMS 응답을 읽지 못함")
        raise LlmError("LLM_BAD_RESPONSE", latency_ms=elapsed()) from None

    latency_ms = elapsed()
    usage = payload.get("usage") or {} if isinstance(payload, dict) else {}
    try:
        text = payload["choices"][0]["message"]["content"]
        content = json.loads(text)
    except (KeyError, IndexError, TypeError, ValueError):
        raise LlmError("LLM_BAD_RESPONSE", latency_ms=latency_ms) from None
    if not isinstance(content, dict):
        raise LlmError("LLM_BAD_RESPONSE", latency_ms=latency_ms)

    return ChatResult(
        content=content,
        model=str(payload.get("model") or chat_model())[:50],
        prompt_tokens=int(usage.get("prompt_tokens") or 0),
        completion_tokens=int(usage.get("completion_tokens") or 0),
        latency_ms=latency_ms,
    )
