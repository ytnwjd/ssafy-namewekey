"""Bluesky 게시글 기술 추출 및 skill_id 연결."""

import json
import logging
from typing import Mapping

from common.extract_skills import extract_skills


logger = logging.getLogger(__name__)


def make_skill_id_extractor(slug_to_id: Mapping[str, str]):
    """기술 slug를 실제 skill_id 문자열로 변환하는 함수를 만든다."""
    def extract_ids(text: str) -> list[str]:
        slugs = extract_skills(text)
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
