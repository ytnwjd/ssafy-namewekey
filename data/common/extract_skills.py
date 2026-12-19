"""채용 공고 및 Backend에서 사용하는 공통 기술 추출 모듈."""

import re
import unicodedata

from functools import lru_cache

from .skill_dictionary import DEFAULT_PATH, load_dictionary


# 기존 Spark 기술 추출 정책과 동일한 한국어 조사 목록
PARTICLES = (
    "은", "는", "이", "가", "을", "를",
    "의", "에", "에서", "에게", "으로", "로",
    "와", "과", "도", "만", "부터", "까지",
    "보다", "처럼", "마다", "이나", "나",
    "랑", "이랑", "하고",
)

SORTED_PARTICLES = tuple(
    sorted(PARTICLES, key=lambda value: (-len(value), value))
)


def _is_word_char(char: str) -> bool:
    """Java 정규식의 Unicode 문자·숫자·밑줄 경계를 판정한다."""

    return (
        char == "_"
        or unicodedata.category(char)[0] in {"L", "N"}
    )


def _has_left_boundary(text: str, start: int) -> bool:
    """기술명 앞에 다른 단어가 결합되어 있는지 확인한다."""

    return start == 0 or not _is_word_char(text[start - 1])


def _has_right_boundary(text: str, end: int) -> bool:
    """기술명 뒤의 일반 경계 또는 허용된 한국어 조사를 검사한다."""

    if end == len(text):
        return True

    if not _is_word_char(text[end]):
        return True

    for particle in SORTED_PARTICLES:
        if not text.startswith(particle, end):
            continue

        particle_end = end + len(particle)

        if particle_end == len(text):
            return True

        if not _is_word_char(text[particle_end]):
            return True

    return False


@lru_cache(maxsize=1)
def _load_patterns() -> tuple:
    """기술 사전을 검증하고 별칭별 정규식을 생성하여 캐싱한다."""

    skills = load_dictionary(DEFAULT_PATH)

    if not skills:
        raise ValueError("Skill dictionary is empty")

    patterns = []

    for skill in skills:
        slug = skill["slug"]

        flags = 0 if skill["is_strict"] else re.IGNORECASE

        for value in skill["aliases"]:
            alias = value.strip()

            pattern = re.escape(alias)

            # C가 C++ 또는 C#에 포함되어 검출되는 것을 방지한다.
            if slug == "c" and alias == "C":
                pattern += r"(?![+#])"

            # Lookahead를 이용해 중첩된 매칭 위치도 확인한다.
            compiled = re.compile(
                rf"(?=({pattern}))",
                flags,
            )

            patterns.append((slug, compiled))

    return tuple(patterns)


def extract_skills(text: str) -> list[str]:
    """기술 slug를 중복 없이 최초 등장 순서로 반환한다."""

    if not isinstance(text, str):
        raise TypeError("text must be a string")

    if not text.strip():
        return []

    # Unicode 표현을 NFC로 통일한다.
    text = unicodedata.normalize("NFC", text)

    first_matches = {}

    for slug, pattern in _load_patterns():

        for match in pattern.finditer(text):

            start, end = match.span(1)

            if not _has_left_boundary(text, start):
                continue

            if not _has_right_boundary(text, end):
                continue

            # 최초 등장 위치, 매칭 길이, slug 순으로 정렬한다.
            match_key = (
                start,
                end - start,
                slug,
            )

            previous = first_matches.get(slug)

            if previous is None or match_key < previous:
                first_matches[slug] = match_key

            # 현재 별칭의 첫 번째 유효한 매칭만 사용한다.
            break

    return sorted(
        first_matches,
        key=first_matches.__getitem__,
    )
