"""구역별 기술 후보와 보수적인 정책 검토 근거를 생성한다."""

import re
import unicodedata
from functools import lru_cache

from .extract_skills import extract_skills
from .job_sections import split_job_sections
from .skill_dictionary import DEFAULT_PATH, load_dictionary


ALTERNATIVE = re.compile(
    r"\bor\b|또는|혹은|중\s*(?:하나|한\s*가지|택\s*1)|택\s*1",
    re.IGNORECASE,
)

NEGATION = re.compile(
    r"필수(?:가|는)?\s*(?:아니|아님)"
    r"|필요(?:가|는)?\s*없"
    r"|불필요|없어도|않아도|사용하지|요구하지"
    r"|경험(?:은|이|과|에)?\s*무관"
)


@lru_cache(maxsize=1)
def _dictionary():
    return load_dictionary(DEFAULT_PATH)


def _exact_skill(text):
    text = unicodedata.normalize("NFC", text.strip())
    matches = set()
    for skill in _dictionary():
        for alias in skill["aliases"]:
            alias = unicodedata.normalize("NFC", alias.strip())
            if (text == alias if skill["is_strict"] else text.casefold() == alias.casefold()):
                matches.add(skill["slug"])
    # Nested or overlapping extractor matches require review.
    if len(matches) == 1 and set(extract_skills(text)) == matches:
        return next(iter(matches))
    return None


def explicit_alternative(fragment):
    """Only a full, unambiguous OR expression of registered skill aliases."""
    text = re.sub(r"^[•·*\-]\s*", "", fragment.strip()).rstrip(" .")
    text = re.sub(
        '\\s+(?:기반\\s+개발\\s+실무\\s+경험|기반\\s+개발\\s+경험|기반\\s+사용\\s+경험|기반\\s+실무\\s+경험|기반\\s+경험|개발\\s+실무\\s+경험|개발\\s+경험|사용\\s+경험|실무\\s+경험|경험|경험자|개발\\s+가능|사용\\s+가능)(?:\\s+필수)?$',
        "", text,
    )
    list_suffix = re.search(r"\s+중\s*(?:하나|한\s*가지|택\s*1)$", text)
    if list_suffix:
        text = text[:list_suffix.start()]
        parts = re.split(r"\s*[,，]\s*|\s+(?:또는|혹은|or)\s+", text, flags=re.I)
    else:
        parts = re.split(r"\s+(?:또는|혹은|or)\s+", text, flags=re.I)
    if len(parts) < 2:
        return None
    slugs = [_exact_skill(part) for part in parts]
    if None in slugs or len(set(slugs)) != len(slugs):
        return None
    return sorted(slugs)


def extract_job_skills(raw_text):
    """원문에서 후보를 계산하며 정답 파일에는 접근하지 않는다."""
    sections = split_job_sections(raw_text)

    detected_required = extract_skills(sections["required_text"])
    detected_preferred = extract_skills(sections["preferred_text"])

    reasons = set()
    evidence = []
    groups = []
    group_sources = []
    ungrouped = set()

    if not sections["required_heading_count"]:
        reasons.add("REQUIRED_SECTION_MISSING")

    if sections["blocking_unknown_headings"]:
        reasons.add("UNKNOWN_SECTION_HEADING")

    for field in ("required", "preferred"):
        text = sections[f"{field}_text"]

        # 학력·경력 등과 기술 조건이 구분된 조각에서 검토한다.
        # 모든 자연어 조건을 해석하는 파서는 아니다.
        fragments = [
            (piece, "/" in line)
            for line in re.split(r"[\n;；]+", text)
            for piece in line.split("/")
        ]
        for fragment, mixed_slash in fragments:
            fragment = fragment.strip()
            if not fragment:
                continue

            detected = extract_skills(fragment)
            if not detected:
                continue

            fragment_reasons = []

            if NEGATION.search(fragment):
                fragment_reasons.append("NEGATED_SKILL_REVIEW_REQUIRED")

            if ALTERNATIVE.search(fragment):
                alternatives = (
                    explicit_alternative(fragment)
                    if not fragment_reasons and not mixed_slash else None
                )
                if alternatives and set(alternatives) == set(detected):
                    groups.append({"skills": alternatives, "is_required": field == "required"})
                    group_sources.append((field, fragment))
                else:
                    fragment_reasons.append("ALTERNATIVE_SKILL_POLICY_PENDING")
            else:
                ungrouped.update(detected)

            if fragment_reasons:
                reasons.update(fragment_reasons)
                evidence.append({
                    "section": field,
                    "text": fragment,
                    "detected_skills": detected,
                    "reason_codes": fragment_reasons,
                })

    # Current relational representation intentionally supports disjoint groups only.
    # A repeated slug could change boolean semantics; hold the entire row.
    grouped = set()
    for group, (field, fragment) in zip(groups, group_sources):
        members = set(group["skills"])
        if members & (grouped | ungrouped):
            reasons.add("ALTERNATIVE_SKILL_POLICY_PENDING")
            evidence.append({
                "section": field, "text": fragment,
                "detected_skills": sorted(members),
                "reason_codes": ["ALTERNATIVE_SKILL_POLICY_PENDING"],
            })
        grouped.update(members)

    # Review-only candidates are not completeness or semantic approval.
    # Exclude a slug from both groups if any detected ambiguous fragment
    # mentions it; this also prevents promotion/demotion across sections.
    ambiguous_slugs = {
        slug for item in evidence for slug in item["detected_skills"]
    } | grouped
    review_required_candidates = [
        slug for slug in detected_required if slug not in ambiguous_slugs
    ]
    review_preferred_candidates = [
        slug for slug in detected_preferred
        if slug not in ambiguous_slugs and slug not in set(detected_required)
    ]

    review_required = bool(reasons)

    # 구분하지 못한 조건이 있으면 행 전체의 자동 관계 후보를 보류한다.
    if review_required:
        required_candidates = []
        preferred_candidates = []
    else:
        required_candidates = [slug for slug in detected_required if slug not in grouped]
        required_set = set(required_candidates)
        preferred_candidates = [
            slug for slug in detected_preferred
            if slug not in required_set and slug not in grouped
        ]

    return {
        "raw_text": raw_text,
        "required_text": sections["required_text"],
        "preferred_text": sections["preferred_text"],
        "detected_required_skills": detected_required,
        "detected_preferred_skills": detected_preferred,
        "required_skill_candidates": required_candidates,
        "preferred_skill_candidates": preferred_candidates,
        "alternative_skill_groups": [] if review_required else groups,
        "review_only_alternative_groups": groups if review_required else [],
        "review_required": review_required,
        "review_reasons": sorted(reasons),
        "review_evidence": evidence,
        "unknown_headings": sections["unknown_headings"],
        "blocking_unknown_headings": sections["blocking_unknown_headings"],
        "nonqualification_unknown_headings": sections["nonqualification_unknown_headings"],
        "review_only_required_candidates": review_required_candidates if review_required else [],
        "review_only_preferred_candidates": review_preferred_candidates if review_required else [],
        "ambiguous_skill_slugs": sorted(ambiguous_slugs) if review_required else [],
        "semantic_validation_complete": False,
        "service_import_approved": False,
    }


def extract_keyword_skills(keywords):
    """원본 keywords에서 모델 입력용 canonical skill slug를 추출한다."""

    if keywords is None:
        return []

    if isinstance(keywords, str):
        values = keywords.split(",")
    elif isinstance(keywords, (list, tuple)):
        values = keywords
    else:
        raise TypeError("keywords must be a string or array")

    values = [value.strip() for value in values if isinstance(value, str)]
    values = [value for value in values if value]
    return extract_skills(" | ".join(values))
