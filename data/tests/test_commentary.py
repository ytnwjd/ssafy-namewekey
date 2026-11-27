"""AI 해설: GMS 호출은 가짜 post로 대신한다 (크레딧을 쓰지 않음)."""

import json
from datetime import date, timedelta

import pytest
import requests

from report import commentary as commentary_module
from report.commentary import build_facts, extract_text, generate_commentary
from report.period_compare import DayStat, build_comparison

RUN_DATE = date(2026, 11, 20)
ORDER = ["실적", "채용", "기타"]


def _comparison(with_today=True):
    """전날 · 오늘 이틀치 비교. with_today=False면 기준일 데이터가 없는 경우."""
    days = {
        RUN_DATE - timedelta(days=1): DayStat(
            RUN_DATE - timedelta(days=1), 4, {"실적": 4}, {"네이버": 2}, ["반도체"]
        )
    }
    if with_today:
        days[RUN_DATE] = DayStat(RUN_DATE, 6, {"실적": 5, "채용": 1}, {"네이버": 4}, ["AI"])
    return build_comparison(days, RUN_DATE, ORDER)


class FakeResponse:
    """requests.Response 대신 쓰는 응답. status_code와 JSON 본문만 흉내 낸다."""

    def __init__(self, status_code=200, body=None):
        self.status_code = status_code
        self.body = body or {}

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.HTTPError(f"{self.status_code}")

    def json(self):
        return self.body


class FakePost:
    """requests.post 대신 쓰는 함수. 준비한 응답 · 예외를 순서대로 돌려주고 호출을 기록한다."""

    def __init__(self, *results):
        self.results = list(results)
        self.calls = []

    def __call__(self, url, headers, json, timeout):
        self.calls.append({"url": url, "headers": headers, "json": json})
        result = self.results.pop(0)
        if isinstance(result, Exception):
            raise result
        return result


OK_BODY = {
    "status": "completed",
    "output": [
        {"type": "reasoning", "summary": []},
        {
            "type": "message",
            "content": [{"type": "output_text", "text": "전날보다 기사가 2건 늘었습니다."}],
        },
    ],
    "usage": {"input_tokens": 300, "output_tokens": 80},
}


def _generate(post, **overrides):
    """기본 옵션(키 있음 · 켜짐)으로 generate_commentary를 부른다. overrides로 바꿀 수 있다."""
    options = {
        "api_key": "test-key",
        "base_url": "https://gms.example/v1/",
        "model": "gpt-6-luna",
        "enabled": True,
        "post": post,
    }
    options.update(overrides)
    return generate_commentary(_comparison(), **options)


@pytest.fixture(autouse=True)
def no_sleep(monkeypatch):
    """재시도 대기를 없애 테스트를 빠르게 한다."""
    monkeypatch.setattr(commentary_module.time, "sleep", lambda _seconds: None)


def test_generates_text_with_responses_api():
    post = FakePost(FakeResponse(body=OK_BODY))

    result = _generate(post)

    assert result.text == "전날보다 기사가 2건 늘었습니다."
    call = post.calls[0]
    assert call["url"] == "https://gms.example/v1/responses"
    assert call["headers"]["Authorization"] == "Bearer test-key"
    assert call["json"]["model"] == "gpt-6-luna"
    assert "max_output_tokens" in call["json"]


def test_input_contains_only_computed_numbers():
    facts = json.loads(json.dumps(build_facts(_comparison()), ensure_ascii=False))

    assert facts["기준일"] == "2026-11-20"
    labels = [item["항목"] for item in facts["전날 대비 기사 수"]]
    assert labels == ["전체", "실적", "채용"]  # 양쪽 다 0인 '기타'는 뺀다
    assert facts["키워드 순위"] == {"오늘 새로 진입": ["AI"], "오늘 빠짐": ["반도체"]}


@pytest.mark.parametrize(
    "overrides, reason_part",
    [({"enabled": False}, "꺼져"), ({"api_key": None}, "GMS_API_KEY")],
)
def test_skips_call_when_disabled_or_no_key(overrides, reason_part):
    post = FakePost()

    result = _generate(post, **overrides)

    assert result.text is None
    assert reason_part in result.reason
    assert post.calls == []


def test_skips_call_when_run_date_has_no_data():
    post = FakePost()

    result = generate_commentary(
        _comparison(with_today=False),
        api_key="k",
        base_url="https://gms.example/v1",
        model="gpt-6-luna",
        post=post,
    )

    assert result.text is None
    assert post.calls == []


def test_retries_once_on_server_error():
    post = FakePost(FakeResponse(503), FakeResponse(body=OK_BODY))

    assert _generate(post).text
    assert len(post.calls) == 2


def test_does_not_retry_client_error():
    post = FakePost(FakeResponse(401))

    result = _generate(post)

    assert result.text is None
    assert len(post.calls) == 1


def test_timeout_returns_reason_instead_of_raising():
    post = FakePost(requests.Timeout(), requests.Timeout())

    result = _generate(post)

    assert result.text is None
    assert "GMS" in result.reason


def test_incomplete_response_is_not_used():
    body = {"status": "incomplete", "incomplete_details": {"reason": "max_output_tokens"}}

    assert _generate(FakePost(FakeResponse(body=body))).text is None


def test_extract_text_prefers_output_text_field():
    assert extract_text({"output_text": " 요약 "}) == "요약"
