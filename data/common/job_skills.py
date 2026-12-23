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
    """Parse only unambiguous OR groups of registered skill aliases."""

    text = unicodedata.normalize("NFC", fragment.strip())
    text = re.sub(r"^[•·*∘\-]\s*", "", text).rstrip(" .")

    if NEGATION.search(text):
        return None

    if "/" in text or "+" in text:
        return None

    original_skills = set(extract_skills(text))

    # A parenthesized alternative is allowed only when its
    # entire content is an explicit alternative skill alias.
    text = re.sub(
        r"\s*\(\s*(또는|혹은|or)\s+([^()]+)\)",
        r" \1 \2",
        text,
        flags=re.IGNORECASE,
    )

    # Shared qualification suffixes observed in Wanted data.
    # Anchored patterns prevent stripping independent clauses.
    suffixes = (
        r"\s+기반\s+서버\s+애플리케이션\s+개발\s+경험",
        r"\s+환경에서\s+인프라를\s+구축하거나\s+운영한\s+경험이\s+있는\s+분",
        r"\s+환경에서\s+서비스를\s+운영해보신\s+분",
        r"\s*으로\s+백엔드\s+서비스를\s+개발해\s+본\s+분",
        r"\s*를\s+능숙하게\s+활용해\s+서비스를\s+개발해보신\s+분",
        r"\s+에\s+대한\s+이해가\s+깊음",
        r"\s+기반\s+백엔드\s+개발\s+기본기",
        r"\s+기반\s+서비스를\s+개발하고\s+운영해\s+보신\s+분",
        r"\s+로\s+완성된\s+서비스를\s+개발,\s*배포,\s*운영한\s+경험이\s+있으신\s+분",
        r"\s*에\s+대한\s+깊은\s+이해와\s+실무\s+경험이\s+있으신\s+분",
        r"\s+클라우드\s+인프라\s+운영\s+경험이\s+있으신\s+분",
        r"\s*로\s+업무\s+자동화·사내\s+도구를\s+구현하고\s+운영해\s+본\s+경험",
        r"\s*로\s+백엔드\s+코드를\s+읽고\s+수정한\s+경험",
        r"\s+기반\s+개발\s+실무\s+경험",
        r"\s+기반\s+개발\s+경험",
        r"\s+기반\s+사용\s+경험",
        r"\s+기반\s+실무\s+경험",
        r"\s+기반\s+경험",
        r"\s+개발\s+실무\s+경험",
        r"\s+개발\s+경험",
        r"\s+사용\s+경험",
        r"\s+실무\s+경험",
        r"\s+경험자",
        r"\s+경험",
        r"\s+개발\s+가능",
        r"\s+사용\s+가능",
    )

    list_suffix = re.search(
        r"\s+중\s*(?:"
        r"하나\s+이상을\s+활용한\s+백엔드\s+개발\s+경험이\s+있으신\s+분"
        r"|하나의\s+언어로\s+프로젝트를\s+완성해\s+본\s+경험"
        r"|하나(?:\s+이상)?"
        r"|한\s*가지"
        r"|택\s*1"
        r")$",
        text,
    )

    if not list_suffix:
        text = re.sub(
            "(?:" + "|".join(suffixes) + r")(?:\s+필수)?$",
            "",
            text,
        )

        list_suffix = re.search(
            r"\s+중\s*(?:하나(?:\s+이상)?|한\s*가지|택\s*1)$",
            text,
        )

    if list_suffix:
        text = text[:list_suffix.start()]

        parts = re.split(
            r"\s*[,，]\s*|\s+(?:또는|혹은|or)\s+",
            text,
            flags=re.IGNORECASE,
        )
    else:
        parts = re.split(
            r"\s+(?:또는|혹은|or)\s+",
            text,
            flags=re.IGNORECASE,
        )

    if len(parts) < 2:
        return None

    slugs = [_exact_skill(part) for part in parts]

    if None in slugs or len(set(slugs)) != len(slugs):
        return None

    if set(slugs) != original_skills:
        return None

    return sorted(slugs)



def _extract_matching_skills(text):
    """Normalize matching candidates without changing ML detections."""
    detected = extract_skills(text)

    if "spring" not in detected or "spring-boot" not in detected:
        return detected

    masked = re.sub(
        r"Spring\s+Framework\s*\(\s*Spring[\s-]*Boot\s*\)",
        " ",
        text,
        flags=re.IGNORECASE,
    )

    masked = re.sub(
        r"Spring[\s-]*Boot",
        " ",
        masked,
        flags=re.IGNORECASE,
    )

    if "spring" not in extract_skills(masked):
        return [slug for slug in detected if slug != "spring"]

    return detected


# HTML/CSS is a conventional paired web-development stack, not a choice.
# Do not generalize this exception to arbitrary slash-separated technologies.
HTML_CSS_PAIR = re.compile(r"(?<![\w/])HTML\s*/\s*CSS(?![\w/])", re.IGNORECASE)


def _normalize_matching_line(text):
    return HTML_CSS_PAIR.sub("HTML, CSS", text)


def _has_ambiguous_skill_list(text):
    return bool(_ambiguous_skill_list_lines(text))


def _ambiguous_skill_list_lines(text):
    """Return only lines whose list semantics cannot be safely closed."""
    ambiguous = []
    for line in re.split(r"[\n;；]+", text):
        line = line.strip()
        if not line:
            continue

        normalized = _normalize_matching_line(line)
        if "/" in normalized:
            parts = normalized.split("/")
            if sum(bool(extract_skills(part)) for part in parts) >= 2:
                ambiguous.append(line)
                continue

        for match in re.finditer(r"등(?:을|의|과|이나)?(?=\s|$)", normalized):
            prefix = normalized[:match.start()]
            if "," in prefix or "，" in prefix:
                if len(extract_skills(prefix)) >= 2:
                    ambiguous.append(line)
                    break

    return ambiguous


def extract_job_skills(raw_text):
    """원문에서 후보를 계산하며 정답 파일에는 접근하지 않는다."""
    sections = split_job_sections(raw_text)

    detected_required = extract_skills(sections["required_text"])
    detected_preferred = extract_skills(sections["preferred_text"])

    matching_required = _extract_matching_skills(
        sections["required_text"]
    )
    matching_preferred = _extract_matching_skills(
        sections["preferred_text"]
    )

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

        ambiguous_lines = _ambiguous_skill_list_lines(text)
        if ambiguous_lines:
            reasons.add("AMBIGUOUS_SKILL_LIST_REVIEW_REQUIRED")
            for ambiguous_line in ambiguous_lines:
                evidence.append({
                    "section": field,
                    "text": ambiguous_line,
                    "detected_skills": _extract_matching_skills(ambiguous_line),
                    "reason_codes": ["AMBIGUOUS_SKILL_LIST_REVIEW_REQUIRED"],
                })

        # 학력·경력 등과 기술 조건이 구분된 조각에서 검토한다.
        # 모든 자연어 조건을 해석하는 파서는 아니다.
        fragments = [
            (piece, "/" in normalized)
            for line in re.split(r"[\n;；]+", text)
            for normalized in [_normalize_matching_line(line)]
            for piece in normalized.split("/")
        ]
        for fragment, mixed_slash in fragments:
            fragment = fragment.strip()
            if not fragment:
                continue

            detected = _extract_matching_skills(fragment)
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
        slug for slug in matching_required if slug not in ambiguous_slugs
    ]
    review_preferred_candidates = [
        slug for slug in matching_preferred
        if slug not in ambiguous_slugs and slug not in set(detected_required)
    ]

    review_required = bool(reasons)

    # 구분하지 못한 조건이 있으면 행 전체의 자동 관계 후보를 보류한다.
    if review_required:
        required_candidates = []
        preferred_candidates = []
    else:
        required_candidates = [slug for slug in matching_required if slug not in grouped]
        required_set = set(required_candidates)
        preferred_candidates = [
            slug for slug in matching_preferred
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
