"""Bluesky 게시글 기술 추출 및 skill_id 연결."""

from typing import Mapping

from common.extract_skills import extract_skills


def make_skill_id_extractor(slug_to_id: Mapping[str, str]):
    """기술 slug를 실제 skill_id 문자열로 변환하는 함수를 만든다."""
    def extract_ids(text: str) -> list[str]:
        slugs = extract_skills(text)
        missing = [slug for slug in slugs if slug not in slug_to_id]

        if missing:
            raise ValueError(f"Unmapped skill slugs: {missing}")

        return list(dict.fromkeys(
            slug_to_id[slug] for slug in slugs
        ))

    return extract_ids
