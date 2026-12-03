"""스킬 별칭의 Java 정규식을 구성한다."""

import re

WORD_CHARS = r"[\p{L}\p{N}_]"
LEFT_BOUNDARY = rf"(?<!{WORD_CHARS})"
RIGHT_BOUNDARY = rf"(?!{WORD_CHARS})"

PARTICLES = (
    "은", "는", "이", "가", "을", "를", "의", "에", "에서", "에게", "으로", "로",
    "와", "과", "도", "만", "부터", "까지", "보다", "처럼", "마다", "이나", "나",
    "랑", "이랑", "하고",
)
PARTICLE_ALTERNATIVES = "|".join(sorted(PARTICLES, key=lambda particle: (-len(particle), particle)))
PARTICLE_RIGHT_BOUNDARY = (
    rf"(?:{RIGHT_BOUNDARY}|(?=(?:{PARTICLE_ALTERNATIVES}){RIGHT_BOUNDARY}))"
)


def build_alias_pattern(slug, aliases, is_strict):
    """등록 별칭과 기술의 대소문자 정책을 하나의 Java 정규식으로 합친다."""
    flags = "" if is_strict else "(?iu)"
    alternatives = []
    for value in aliases:
        alias = value.strip()
        escaped = re.escape(alias)
        if slug == "c" and alias == "C":
            escaped += r"(?![+#])"
        alternatives.append(escaped)
    return rf"{flags}{LEFT_BOUNDARY}(?:{'|'.join(alternatives)}){PARTICLE_RIGHT_BOUNDARY}"
