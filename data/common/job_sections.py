"""명시적 구역 제목으로 자격요건과 우대사항을 분리한다."""

import re
import unicodedata


ALIASES = {
    "required": (
        "자격요건", "지원자격", "필수요건", "필수사항",
        "Requirements", "Qualifications",
        "Required Qualifications",
    ),
    "preferred": (
        "우대사항", "우대요건",
        "Preferred", "Preferred Qualifications", "Nice to have",
    ),
    "other": (
        "포지션 상세", "회사 소개", "팀 소개",
        "주요업무", "담당업무", "업무내용",
        "Responsibilities", "About us", "About the role",
        "혜택 및 복지", "복리후생", "Benefits",
        "채용 전형", "전형절차", "채용절차",
        "근무 조건", "근무환경", "지원 안내", "지원방법",
    ),
}


def heading_key(value):
    normalized = unicodedata.normalize("NFC", value)
    return re.sub(r"\s+", "", normalized).casefold()


HEADING_TYPES = {
    heading_key(alias): section
    for section, aliases in ALIASES.items()
    for alias in aliases
}

PREFIX = re.compile(r"^(?:#{1,6}\s+|[-*•]\s+|[0-9]+[.)]\s*)")


def inspect_heading(line):
    """구역 종류, 인라인 내용, 미인식 명시 제목 여부를 반환한다."""
    candidate = line.strip()
    markdown_heading = bool(re.match(r"^#{1,6}\s+", candidate))

    # 조합된 제목 장식도 처리하되 본문 원문은 수정하지 않는다.
    for _ in range(3):
        updated = PREFIX.sub("", candidate, count=1)
        if updated == candidate:
            break
        candidate = updated.strip()

    candidate = candidate.replace("：", ":")
    title, separator, inline = candidate.partition(":")
    title = title.strip()

    bracket_heading = title.startswith("[") and title.endswith("]")
    if bracket_heading:
        title = title[1:-1].strip()

    section = HEADING_TYPES.get(heading_key(title))

    if section is not None:
        return section, inline.strip() if separator else "", False

    # 인식하지 못한 명시적 제목은 구역을 끊고 검토 대상으로 남긴다.
    if markdown_heading or bracket_heading:
        return "other", "", True

    return None, "", False


def split_job_sections(text):
    """구역 내용을 순서대로 보존하고 인식 결과를 함께 반환한다."""
    if not isinstance(text, str):
        raise TypeError("raw_text must be a string")

    contents = {"required": [], "preferred": []}
    counts = {"required": 0, "preferred": 0}
    boundaries = []
    unknown_headings = []
    current = "other"

    for line_number, line in enumerate(text.splitlines(), start=1):
        section, inline, unknown = inspect_heading(line)

        if section is not None:
            current = section
            boundaries.append({
                "line_number": line_number,
                "section": section,
                "heading": line,
            })

            if unknown:
                unknown_headings.append({
                    "line_number": line_number,
                    "heading": line,
                })

            if section in contents:
                counts[section] += 1
                if inline:
                    contents[section].append(inline)

            continue

        if current in contents:
            contents[current].append(line)

    return {
        "required_text": "\n".join(contents["required"]).strip(),
        "preferred_text": "\n".join(contents["preferred"]).strip(),
        "required_heading_count": counts["required"],
        "preferred_heading_count": counts["preferred"],
        "boundaries": boundaries,
        "unknown_headings": unknown_headings,
    }
