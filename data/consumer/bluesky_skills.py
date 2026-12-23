"""Bluesky 게시글 기술 추출 및 skill_id 연결."""

import json
import logging
import re
from typing import Mapping

from common.extract_skills import extract_skills


logger = logging.getLogger(__name__)


# URLs can contain aliases in hostnames, paths and file extensions.
_URL_PATTERN = re.compile(r"(?:https?://|www\.)[^\s]+", re.IGNORECASE)

# Bare C and Go are ambiguous in general social-media text.
_C_CONTEXT = re.compile(
    r"(?<!\w)(?:"
    r"C\s*언어"
    r"|C\s+(?i:language|programming|compiler|developer|code)\b"
    r"|(?i:written in|programming in|language)\s+C(?![\w+#])"
    r"|C\s*/\s*C\+\+"
    r")"
)

_GOLANG_ALIAS = re.compile(r"(?<!\w)golang(?!\w)", re.IGNORECASE)

_GO_CONTEXT = re.compile(
    r"(?<!\w)(?:"
    r"(?i:Golang)(?!\w)"
    r"|Go\s*언어"
    r"|고랭"
    r"|Go\s+(?i:language|programming|compiler|developer|module|code)\b"
    r"|(?i:written in|programming in|language)\s+Go(?!\w)"
    r"|Go\s+1\.\d+(?:\.\d+)?\b"
    r")"
)


def extract_bluesky_skills(text: str) -> list[str]:
    """Apply social-media-specific precision rules."""
    cleaned = _URL_PATTERN.sub(" ", text)
    slugs = extract_skills(cleaned)
    if _GOLANG_ALIAS.search(cleaned) and "go" not in slugs:
        slugs = [*slugs, "go"]

    return [
        slug for slug in slugs
        if not (
            (slug == "c" and not _C_CONTEXT.search(cleaned))
            or
            (slug == "go" and not _GO_CONTEXT.search(cleaned))
        )
    ]


def make_skill_id_extractor(slug_to_id: Mapping[str, str]):
    """기술 slug를 실제 skill_id 문자열로 변환하는 함수를 만든다."""
    def extract_ids(text: str) -> list[str]:
        slugs = extract_bluesky_skills(text)
        missing = [slug for slug in slugs if slug not in slug_to_id]

        if missing:
            logger.warning("Unmapped skill slugs: %s", missing)

        return list(dict.fromkeys(
            slug_to_id[slug]
            for slug in slugs
            if slug in slug_to_id
        ))

    return extract_ids


def extract_post_skills(raw, extract_skill_ids):
    """검증된 게시글과 추출된 기술 ID 목록을 반환한다."""
    message = json.loads(raw)
    skill_ids = sorted(set(
        extract_skill_ids(message["payload"]["text"])
    ))
    return raw, skill_ids


def has_mapped_skills(post):
    """유효한 기술 ID가 있는 게시글만 통과시킨다."""
    return bool(post[1])


def attach_skill_filter(stream, extract_skill_ids):
    """기술 추출 및 필터링을 URI 중복 제거 전에 연결한다."""
    from pyflink.common import Types

    return (
        stream
        .map(
            lambda raw: extract_post_skills(
                raw, extract_skill_ids
            ),
            output_type=Types.TUPLE([
                Types.STRING(),
                Types.LIST(Types.STRING()),
            ]),
        )
        .name("bluesky-skill-extraction")
        .filter(has_mapped_skills)
        .name("bluesky-skill-filter")
    )
