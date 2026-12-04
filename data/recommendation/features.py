"""관련 뉴스 추천의 점수 · 제외 · 순위 규칙.

DB와 네트워크를 쓰지 않는 순수 함수만 둔다. recommender가 후보를 조회한 뒤
기사마다 score → is_excluded를 부르고, 남은 후보를 rank_key로 정렬해 상위 N개를 저장한다.
의미 유사도는 SQL에서 `1 - (embedding <=> 기준 임베딩)`으로 계산해 넘긴다.
"""

import math
import re
import unicodedata
from dataclasses import dataclass
from datetime import datetime

# 항목별 가중치. 합이 1.0이라 종합 점수도 0~1
WEIGHTS = {
    "semantic": 0.35,
    "company": 0.15,
    "skill": 0.15,
    "keyword": 0.10,
    "title": 0.05,
    "category": 0.05,
    "recency": 0.10,
    "time_gap": 0.05,
}
MIN_SIMILARITY = 0.30
MIN_SCORE = 0.25

# is_excluded가 확인하는 순서. 처음 걸린 사유 하나만 돌려준다
EXCLUDE_REASONS = ("self", "future", "same_title", "low_similarity", "low_score")

RECENCY_DAYS = 14  # 후보 최신성: exp(-나이 / 14일)
TIME_GAP_DAYS = 7  # 보도 시점 근접도: exp(-|발행 시각 차이| / 7일)
OTHER_CATEGORY = "기타"  # 분류를 못 한 기사끼리는 같은 분류로 치지 않는다
DIGITS = 4  # 저장 컬럼 NUMERIC(5,4)와 같은 자릿수

SECONDS_PER_DAY = 86400
TITLE_REMOVE = re.compile(r"[^0-9a-z가-힣]")


@dataclass(frozen=True)
class Article:
    """점수 계산에 쓰는 기사 한 건. 임베딩은 담지 않는다."""

    id: int
    title: str
    summary: str  # NULL이면 ''
    category: str
    keywords: tuple[str, ...]
    published_at: datetime  # UTC aware
    collected_at: datetime  # UTC aware
    company_ids: frozenset[int]  # article_company
    skill_slugs: frozenset[str]  # 제목 · 요약에서 찾은 스킬


@dataclass(frozen=True)
class ScoreBreakdown:
    """항목별 점수와 종합 점수. 모두 0~1, 소수 4자리."""

    semantic: float
    company: float
    skill: float
    keyword: float
    title: float
    category: float
    recency: float
    time_gap: float
    total: float


def normalize_title(title):
    """같은 제목을 가리려고 NFKC · 소문자로 바꾼 뒤 한글 · 영문 · 숫자만 남긴다."""
    return TITLE_REMOVE.sub("", unicodedata.normalize("NFKC", title or "").lower())


def jaccard(left, right):
    """두 집합의 Jaccard 유사도. 둘 다 비어 있으면 0."""
    left, right = set(left), set(right)
    union = left | right

    if not union:
        return 0.0

    return len(left & right) / len(union)


def title_bigrams(title):
    """정규화한 제목의 글자 2-gram. 한글은 띄어쓰기가 흔들려 단어보다 2-gram이 낫다."""
    text = normalize_title(title)

    return {text[index : index + 2] for index in range(len(text) - 1)}


def _require_aware(as_of):
    """평가 시각이 시간대 없는 값이면 막는다. UTC 기사 시각과 비교가 어긋나므로."""
    if as_of.tzinfo is None or as_of.utcoffset() is None:
        raise ValueError("as_of must be timezone-aware")


def _days(delta):
    """시간 차이를 일 단위 소수로 바꾼다."""
    return delta.total_seconds() / SECONDS_PER_DAY


def score(base, candidate, as_of, similarity):
    """기준 기사와 후보의 항목별 점수와 종합 점수를 계산한다."""
    _require_aware(as_of)

    age = max(0.0, _days(as_of - candidate.published_at))
    gap = abs(_days(base.published_at - candidate.published_at))
    same_category = base.category == candidate.category and base.category != OTHER_CATEGORY

    items = {
        "semantic": min(1.0, max(0.0, similarity)),
        "company": jaccard(base.company_ids, candidate.company_ids),
        "skill": jaccard(base.skill_slugs, candidate.skill_slugs),
        "keyword": jaccard(
            (keyword.lower() for keyword in base.keywords),
            (keyword.lower() for keyword in candidate.keywords),
        ),
        "title": jaccard(title_bigrams(base.title), title_bigrams(candidate.title)),
        "category": 1.0 if same_category else 0.0,
        "recency": math.exp(-age / RECENCY_DAYS),
        "time_gap": math.exp(-gap / TIME_GAP_DAYS),
    }
    total = sum(WEIGHTS[name] * value for name, value in items.items())

    return ScoreBreakdown(
        **{name: round(value, DIGITS) for name, value in items.items()},
        total=round(total, DIGITS),
    )


def is_excluded(base, candidate, breakdown, as_of):
    """후보를 뺄 사유를 EXCLUDE_REASONS 순서로 확인해 처음 걸린 하나를 돌려준다. 없으면 None."""
    _require_aware(as_of)

    if candidate.id == base.id:
        return "self"

    if candidate.published_at > as_of or candidate.collected_at > as_of:
        return "future"

    base_title = normalize_title(base.title)

    if base_title and base_title == normalize_title(candidate.title):
        return "same_title"

    if breakdown.semantic < MIN_SIMILARITY:
        return "low_similarity"

    if breakdown.total < MIN_SCORE:
        return "low_score"

    return None


def rank_key(candidate, breakdown):
    """정렬 키. 종합 점수 → 의미 유사도 → 최신 발행 → 기사 ID 순서로 앞선다."""
    return (
        -breakdown.total,
        -breakdown.semantic,
        -candidate.published_at.timestamp(),
        candidate.id,
    )
