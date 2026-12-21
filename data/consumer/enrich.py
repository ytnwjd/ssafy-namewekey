"""카테고리·키워드 가공.

Flink에 의존하지 않는 순수 함수라 단위 테스트로 확인한다.

    enrich(title, summary, companies) -> EnrichResult(category, keywords)

- 규칙: config/categories.yaml (판단 방법은 파일 주석 참고)
- 예외를 밖으로 던지지 않는다. 가공에 실패하면 기본값 category="기타", keywords=[]
- 재시도하지 않는다: 같은 입력이면 결과가 같은 규칙 기반 처리라 다시 해도 결과가 같다
- is_excluded(category): exclude_categories(예: 스포츠)에 든 카테고리인지. 수집 단계에서 이런 기사를 버린다
"""

import logging
import re
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

import yaml

logger = logging.getLogger(__name__)

CATEGORIES_PATH = Path(__file__).resolve().parent.parent / "config" / "categories.yaml"
DEFAULT_CATEGORY = "기타"

# 제목 단어 끝에 붙는 조사를 떼어 내 키워드로 쓴다 (길이가 긴 것부터 확인)
_PARTICLES = ("에서", "으로", "에게", "까지", "부터", "은", "는", "이", "가", "을", "를", "의", "에", "와", "과", "도", "로")
_TOKEN_RE = re.compile(r"[0-9A-Za-z가-힣&+]+")


@dataclass(frozen=True)
class EnrichResult:
    category: str = DEFAULT_CATEGORY
    keywords: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class _Category:
    name: str
    keywords: tuple[str, ...]
    patterns: tuple[re.Pattern, ...]


@dataclass(frozen=True)
class _Rules:
    default: str
    title_weight: int
    max_keywords: int
    categories: tuple[_Category, ...]
    stopwords: frozenset[str]
    exclude: frozenset[str] = frozenset()


def _keyword_pattern(keyword: str) -> re.Pattern:
    """영문·숫자로만 된 키워드는 단어 단위로, 한글이 섞인 키워드는 부분 문자열로 찾는다."""
    escaped = re.escape(keyword)
    if re.fullmatch(r"[0-9A-Za-z&+ .\-]+", keyword):
        return re.compile(rf"(?<![0-9A-Za-z]){escaped}(?![0-9A-Za-z])", re.IGNORECASE)
    return re.compile(escaped, re.IGNORECASE)


@lru_cache(maxsize=4)
def load_rules(path: str | Path = CATEGORIES_PATH) -> _Rules:
    with Path(path).open(encoding="utf-8") as f:
        data = yaml.safe_load(f) or {}
    categories = []
    for item in data.get("categories") or []:
        keywords = tuple(str(k) for k in item.get("keywords") or [])
        categories.append(
            _Category(item["name"], keywords, tuple(_keyword_pattern(k) for k in keywords))
        )
    if not categories:
        raise ValueError(f"no categories in {path}")
    return _Rules(
        default=data.get("default") or DEFAULT_CATEGORY,
        title_weight=int(data.get("title_weight", 2)),
        max_keywords=int(data.get("max_keywords", 8)),
        categories=tuple(categories),
        stopwords=frozenset(data.get("stopwords") or []),
        exclude=frozenset(data.get("exclude_categories") or []),
    )


def enrich(
    title: str,
    summary: str | None,
    companies: list[str] | None = None,
    rules_path: str | Path = CATEGORIES_PATH,
) -> EnrichResult:
    """기사 제목·요약으로 카테고리와 키워드를 만든다. 어떤 경우에도 예외를 던지지 않는다."""
    try:
        rules = load_rules(rules_path)
        return _enrich(rules, title or "", summary or "", companies or [])
    except Exception:
        logger.exception("enrich failed, using defaults: title=%r", title)
        return EnrichResult()


def is_excluded(category: str, rules_path: str | Path = CATEGORIES_PATH) -> bool:
    """저장하지 않을 카테고리(exclude_categories)인지. 규칙을 못 읽으면 버리지 않는다(False)."""
    try:
        return category in load_rules(rules_path).exclude
    except Exception:
        logger.exception("could not load exclude_categories, keeping article: category=%r", category)
        return False


def _enrich(rules: _Rules, title: str, summary: str, companies: list[str]) -> EnrichResult:
    best_name, best_score = rules.default, 0
    matched_keywords: list[str] = []

    for category in rules.categories:
        score = 0
        for keyword, pattern in zip(category.keywords, category.patterns):
            in_title = len(pattern.findall(title))
            in_summary = len(pattern.findall(summary))
            if in_title or in_summary:
                score += in_title * rules.title_weight + in_summary
                matched_keywords.append(keyword)
        if score > best_score:  # 동점이면 먼저 나온 카테고리 유지
            best_name, best_score = category.name, score

    keywords = _unique([*companies, *matched_keywords, *_title_terms(title, rules.stopwords)])
    return EnrichResult(category=best_name, keywords=keywords[: rules.max_keywords])


def _title_terms(title: str, stopwords: frozenset[str]) -> list[str]:
    terms = []
    for token in _TOKEN_RE.findall(title):
        for particle in _PARTICLES:
            if len(token) > len(particle) + 1 and token.endswith(particle):
                token = token[: -len(particle)]
                break
        if len(token) >= 2 and token not in stopwords and not token.isdigit():
            terms.append(token)
    return terms


def _unique(items: list[str]) -> list[str]:
    seen: set[str] = set()
    result = []
    for item in items:
        key = item.strip().lower()
        if key and key not in seen:
            seen.add(key)
            result.append(item.strip())
    return result
