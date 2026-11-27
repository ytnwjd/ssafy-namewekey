"""기간 비교 AI 해설 (8회차 F806). GMS Responses API로 한 단락을 만든다.

- 엔드포인트: POST {GMS_BASE_URL}/responses, 모델 GMS_CHAT_MODEL (기본 gpt-6-luna)
- 모델에는 period_compare가 계산한 숫자만 넘긴다 (원본 기사 · 개인 정보 없음)
- 실패해도 리포트는 만든다: 키 없음 · 꺼짐 · timeout · API 오류 · 빈 응답이면
  Commentary.text=None과 이유를 돌려주고, PDF에는 "해설을 만들지 못했습니다"로 표시한다
- 재시도: timeout · 연결 오류 · 429 · 5xx만 한 번 더. 크레딧이 토큰 단위로 차감되므로 많이 하지 않는다
"""

import json
import logging
import time
from collections.abc import Callable
from dataclasses import dataclass

import requests

from report.period_compare import Change, Comparison

logger = logging.getLogger(__name__)

MAX_ATTEMPTS = 2
TIMEOUT_SECONDS = 60
MAX_OUTPUT_TOKENS = 1200  # 추론 토큰도 여기에 포함된다. 한 단락(약 300자)에 충분한 여유
_RETRY_STATUS = {408, 409, 429, 500, 502, 503, 504}

INSTRUCTIONS = (
    "너는 기업 뉴스 통계를 설명하는 데이터 분석가다. 주어진 JSON의 숫자만 근거로 "
    "한국어 한 단락(3~5문장, 300자 이내)을 쓴다. 전날 대비와 최근 7일 하루 평균 변화 중 "
    "눈에 띄는 것을 고르고, 숫자는 그대로 인용한다. JSON에 없는 사실 · 원인 · 전망은 "
    "추측하지 않는다. '비교 불가'인 항목은 데이터가 없어서 비교하지 못했다고만 쓴다. "
    "제목 · 목록 · 마크다운 없이 문장만 쓴다."
)


@dataclass(frozen=True)
class Commentary:
    """해설 결과. text가 None이면 reason에 만들지 못한 이유."""

    text: str | None
    reason: str = ""
    model: str = ""


class CommentaryError(RuntimeError):
    """응답은 왔지만 쓸 수 있는 해설이 없을 때."""


def _change_dict(change: Change, digits: int) -> dict:
    """Change 하나를 모델 입력용 dict로 바꾼다. 숫자는 digits자리로 반올림."""
    return {
        "항목": change.label,
        "현재": round(change.current, digits),
        "비교": None if change.previous is None else round(change.previous, digits),
        "증감률": change.rate_text,
    }


def build_facts(comparison: Comparison) -> dict:
    """모델에 넘길 숫자 묶음. 0인 카테고리는 빼서 입력 토큰을 줄인다."""
    recent, prior = comparison.recent, comparison.prior

    def nonzero(changes: list[Change], digits: int) -> list[dict]:
        """첫 항목(전체)은 항상 넣고, 나머지는 양쪽 다 0이면 뺀다."""
        return [
            _change_dict(change, digits)
            for index, change in enumerate(changes)
            if index == 0 or change.current or change.previous
        ]

    facts = {
        "기준일": comparison.run_date.isoformat(),
        "전날 대비 기사 수": nonzero(comparison.day_changes, 0),
        "최근 7일 하루 평균 vs 그 전 7일": {
            "최근 기간": f"{recent.start} ~ {recent.end} (데이터 {recent.days}일)",
            "이전 기간": f"{prior.start} ~ {prior.end} (데이터 {prior.days}일)",
            "항목": nonzero(comparison.week_changes, 1),
        },
        "하루 평균 변화가 큰 기업": [_change_dict(c, 1) for c in comparison.company_movers],
    }
    shift = comparison.keyword_shift
    if shift is not None:
        facts["키워드 순위"] = {
            "오늘 새로 진입": shift.entered,
            "오늘 빠짐": shift.dropped,
        }
    return facts


def extract_text(body: dict) -> str:
    """Responses API 응답에서 문장을 꺼낸다. 잘린 응답(incomplete)은 쓰지 않는다."""
    if body.get("status") == "incomplete":
        reason = (body.get("incomplete_details") or {}).get("reason", "unknown")
        raise CommentaryError(f"response incomplete: {reason}")
    if isinstance(body.get("output_text"), str) and body["output_text"].strip():
        return body["output_text"].strip()
    parts = []
    for item in body.get("output") or []:
        if item.get("type") != "message":
            continue
        for content in item.get("content") or []:
            if content.get("type") == "output_text":
                parts.append(content.get("text", ""))
    text = "".join(parts).strip()
    if not text:
        raise CommentaryError("response has no output_text")
    return text


def _post_with_retry(post: Callable, url: str, headers: dict, payload: dict) -> dict:
    """timeout · 연결 오류 · 429 · 5xx만 재시도. 나머지 오류는 바로 올린다."""
    for attempt in range(1, MAX_ATTEMPTS + 1):
        try:
            response = post(url, headers=headers, json=payload, timeout=TIMEOUT_SECONDS)
        except (requests.Timeout, requests.ConnectionError):
            if attempt == MAX_ATTEMPTS:
                raise
        else:
            if response.status_code not in _RETRY_STATUS or attempt == MAX_ATTEMPTS:
                response.raise_for_status()
                return response.json()
        logger.warning("commentary request retry: attempt=%d", attempt)
        time.sleep(attempt)
    raise AssertionError("unreachable")


def generate_commentary(
    comparison: Comparison,
    *,
    api_key: str | None,
    base_url: str,
    model: str,
    enabled: bool = True,
    post: Callable = requests.post,
) -> Commentary:
    """해설 한 단락을 만든다. 어떤 이유로든 실패하면 예외 대신 text=None을 돌려준다."""
    if not enabled:
        return Commentary(None, "해설이 꺼져 있습니다 (REPORT_COMMENTARY=off).", model)
    if not api_key:
        return Commentary(None, "GMS_API_KEY가 없어 해설을 만들지 않았습니다.", model)
    if comparison.today is None:
        return Commentary(None, "기준일 데이터가 없어 해설을 만들지 않았습니다.", model)

    payload = {
        "model": model,
        "instructions": INSTRUCTIONS,
        "input": json.dumps(build_facts(comparison), ensure_ascii=False),
        "max_output_tokens": MAX_OUTPUT_TOKENS,
    }
    try:
        body = _post_with_retry(
            post,
            f"{base_url.rstrip('/')}/responses",
            {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
            payload,
        )
        text = extract_text(body)
    except (requests.RequestException, ValueError, CommentaryError) as exc:
        logger.warning("commentary failed: model=%s error=%s", model, exc)
        return Commentary(None, "해설을 만들지 못했습니다 (GMS 호출 실패).", model)

    usage = body.get("usage") or {}
    logger.info(
        "commentary created: model=%s input_tokens=%s output_tokens=%s",
        model,
        usage.get("input_tokens"),
        usage.get("output_tokens"),
    )
    return Commentary(text, model=model)
