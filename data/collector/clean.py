"""정제 순수 함수 모음.

시간대 기준: 원본에 timezone 정보가 없으면 KST(Asia/Seoul)로 간주하고,
저장 시에는 UTC로 변환한다(실제 변환은 storage 또는 Article 생성 시점에서 수행).
"""

import html
import re
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse
from zoneinfo import ZoneInfo

_TAG_RE = re.compile(r"<[^>]+>")
_WHITESPACE_RE = re.compile(r"\s+")
_KST = ZoneInfo("Asia/Seoul")
_TRACKING_PREFIXES = ("utm_",)
_TRACKING_PARAMS = {"gclid", "fbclid", "ocid"}


def strip_html(text: str | None) -> str | None:
    """HTML 태그 제거 + 엔티티 복원 + 공백 정리."""
    if text is None:
        return None
    no_tags = _TAG_RE.sub("", text)
    unescaped = html.unescape(no_tags)
    return _WHITESPACE_RE.sub(" ", unescaped).strip()


def parse_datetime(value: str | None) -> datetime | None:
    """여러 날짜 형식을 timezone-aware datetime으로 변환.

    RFC 2822(RSS pubDate, 네이버 API pubDate)와 ISO 8601을 순차 시도한다.
    timezone 정보가 없으면 KST(Asia/Seoul)로 간주해 부여.
    모두 실패하면 None을 반환(호출 측에서 collected_at으로 대체).
    """
    if not value:
        return None

    value = value.strip()

    try:
        dt = parsedate_to_datetime(value)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=_KST)
        return dt
    except (TypeError, ValueError):
        pass

    try:
        iso_value = value.replace("Z", "+00:00")
        dt = datetime.fromisoformat(iso_value)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=_KST)
        return dt
    except ValueError:
        pass

    return None


def normalize_url(url: str) -> str:
    """원문 URL 정규화 — 중복 판별 기준(F604)이 되므로 정확해야 한다.

    호스트 소문자화, utm_* 등 추적 쿼리 파라미터 제거,
    끝 슬래시·프래그먼트(#...) 제거.
    """
    parsed = urlparse(url.strip())
    netloc = parsed.netloc.lower()

    kept_params = [
        (k, v)
        for k, v in parse_qsl(parsed.query, keep_blank_values=True)
        if not k.lower().startswith(_TRACKING_PREFIXES) and k.lower() not in _TRACKING_PARAMS
    ]
    query = urlencode(kept_params)

    path = parsed.path
    if path.endswith("/") and path != "/":
        path = path.rstrip("/")

    return urlunparse((parsed.scheme, netloc, path, parsed.params, query, ""))


def validate(article_dict: dict) -> bool:
    """url, title이 없으면 False. 나머지 필드는 없어도 통과."""
    return bool(article_dict.get("url")) and bool(article_dict.get("title"))
