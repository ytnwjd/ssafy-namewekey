"""구역별 기술 후보와 보수적인 정책 검토 근거를 생성한다."""

import re

from .extract_skills import extract_skills
from .job_sections import split_job_sections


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


def extract_job_skills(raw_text):
    """원문에서 후보를 계산하며 정답 파일에는 접근하지 않는다."""
    sections = split_job_sections(raw_text)

    detected_required = extract_skills(sections["required_text"])
    detected_preferred = extract_skills(sections["preferred_text"])

    reasons = set()
    evidence = []

    if not sections["required_heading_count"]:
        reasons.add("REQUIRED_SECTION_MISSING")

    if sections["unknown_headings"]:
        reasons.add("UNKNOWN_SECTION_HEADING")

    for field in ("required", "preferred"):
        text = sections[f"{field}_text"]

        # 학력·경력 등과 기술 조건이 구분된 조각에서 검토한다.
        # 모든 자연어 조건을 해석하는 파서는 아니다.
        for fragment in re.split(r"[\n/;；]+", text):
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
                fragment_reasons.append(
                    "ALTERNATIVE_SKILL_POLICY_PENDING"
                )

            if fragment_reasons:
                reasons.update(fragment_reasons)
                evidence.append({
                    "section": field,
                    "text": fragment,
                    "detected_skills": detected,
                    "reason_codes": fragment_reasons,
                })

    review_required = bool(reasons)

    # 구분하지 못한 조건이 있으면 행 전체의 자동 관계 후보를 보류한다.
    if review_required:
        required_candidates = []
        preferred_candidates = []
    else:
        required_candidates = list(detected_required)
        required_set = set(required_candidates)
        preferred_candidates = [
            slug for slug in detected_preferred
            if slug not in required_set
        ]

    return {
        "raw_text": raw_text,
        "required_text": sections["required_text"],
        "preferred_text": sections["preferred_text"],
        "detected_required_skills": detected_required,
        "detected_preferred_skills": detected_preferred,
        "required_skill_candidates": required_candidates,
        "preferred_skill_candidates": preferred_candidates,
        "review_required": review_required,
        "review_reasons": sorted(reasons),
        "review_evidence": evidence,
        "unknown_headings": sections["unknown_headings"],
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
