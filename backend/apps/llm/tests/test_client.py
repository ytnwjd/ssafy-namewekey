"""GMS 채팅 클라이언트. 실제 네트워크 없이 urlopen을 바꿔 확인한다."""

import io
import json
import urllib.error

import pytest

from apps.llm import client


@pytest.fixture(autouse=True)
def gms(settings):
    settings.GMS_API_KEY = "test-key"
    settings.GMS_BASE_URL = "https://gms.example/v1/"
    settings.GMS_CHAT_MODEL = "test-model"
    settings.GMS_TIMEOUT = 5


class FakeResponse(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


def fake_urlopen(monkeypatch, *, body=None, error=None, seen=None):
    def urlopen(request, timeout):
        if seen is not None:
            seen.append((request, timeout))
        if error is not None:
            raise error
        return FakeResponse(json.dumps(body).encode())

    monkeypatch.setattr(client.urllib.request, "urlopen", urlopen)


def completion(content, usage=None):
    return {
        "model": "gpt-test",
        "choices": [{"message": {"content": content}}],
        "usage": usage or {"prompt_tokens": 12, "completion_tokens": 34},
    }


def test_chat_json_sends_request_and_parses_json(monkeypatch):
    seen = []
    fake_urlopen(monkeypatch, body=completion('{"answers": []}'), seen=seen)

    result = client.chat_json([{"role": "user", "content": "안녕"}], max_tokens=100)

    assert result.content == {"answers": []}
    assert (result.model, result.prompt_tokens, result.completion_tokens) == ("gpt-test", 12, 34)
    request, timeout = seen[0]
    assert request.full_url == "https://gms.example/v1/chat/completions"
    assert request.get_header("Authorization") == "Bearer test-key"
    assert timeout == 5
    sent = json.loads(request.data)
    assert sent["model"] == "test-model"
    assert sent["max_completion_tokens"] == 100
    assert sent["response_format"] == {"type": "json_object"}


def test_missing_key_is_not_configured(monkeypatch, settings):
    settings.GMS_API_KEY = ""
    fake_urlopen(monkeypatch, error=AssertionError("부르면 안 됨"))

    with pytest.raises(client.LlmError) as raised:
        client.chat_json([], max_tokens=10)

    assert raised.value.error_code == "LLM_NOT_CONFIGURED"


@pytest.mark.parametrize(
    "error, code, status",
    [
        (urllib.error.HTTPError("u", 429, "busy", {}, io.BytesIO(b"secret")), "LLM_HTTP_429",
         "failed"),
        (TimeoutError(), "LLM_TIMEOUT", "timeout"),
        (urllib.error.URLError(TimeoutError()), "LLM_TIMEOUT", "timeout"),
        (urllib.error.URLError(ConnectionRefusedError()), "LLM_CONNECTION", "failed"),
    ],
)  # fmt: skip
def test_network_errors(monkeypatch, error, code, status):
    fake_urlopen(monkeypatch, error=error)

    with pytest.raises(client.LlmError) as raised:
        client.chat_json([], max_tokens=10)

    assert (raised.value.error_code, raised.value.status) == (code, status)


@pytest.mark.parametrize(
    "body",
    [
        {},
        {"choices": []},
        completion("JSON 아님"),
        completion("[1, 2]"),
        completion(None),
    ],
)
def test_bad_response(monkeypatch, body):
    fake_urlopen(monkeypatch, body=body)

    with pytest.raises(client.LlmError) as raised:
        client.chat_json([], max_tokens=10)

    assert raised.value.error_code == "LLM_BAD_RESPONSE"
