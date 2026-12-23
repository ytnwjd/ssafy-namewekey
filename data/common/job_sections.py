"""명시적 구역 제목으로 자격요건과 우대사항을 분리한다."""

import re
import unicodedata


ALIASES = {
    "required": (
        "자격요건", "지원자격", "필수요건", "필수사항",
        "Requirements", "Qualifications",
        "Required Qualifications",
        "필수 자격", "필수 자격요건", "필수 기술",
        "주요 역량",
    ),
    "preferred": (
        "우대사항", "우대요건",
        "Preferred", "Preferred Qualifications", "Nice to have",
        "우대 조건", "우대 자격", "우대 기술",
        "이런 분이면 더 좋아요",
        "공통 우대 사항", "이런 분들이면 더 좋아요",
        "이런 경험을 가진 분이면 더 좋아요",
        "이런 경험을 가진 분이라면 더 좋아요!",
        "이런 분이면 더욱 좋습니다", "이런 경험이 있다면 더 좋아요",
        "이런 분들을 환영해요(우대 조건)",
        "이런 경험은 더 잘 맞아요(우대 조건)",
        "우리는 이런 부분을 더 중요하게 봅니다",
    ),
    "other": (
        "포지션 상세", "회사 소개", "팀 소개",
        "주요업무", "담당업무", "업무내용",
        "Responsibilities", "About us", "About the role",
        "이런 일을 해요", "이런 업무를 담당해요",
        "이런 지원을 받아요", "합류하면 함께할 업무예요",
        "합류하게 될 팀에 대해 알려드려요", "이렇게 일해요",
        "이력서는 이렇게 작성하시는 걸 추천해요", "직무 소개",
        "Healthy to be Wealthy", "Connection & Trust",
        "Growth as a Team", "Life Comes First",
        "Support for Focus & Energy", "지원 서류",
        "Culture 조직 문화", "Growth 개인의 성장 지원",
        "Health 잘 먹고 건강하게",
        "혜택 및 복지", "복리후생", "Benefits",
        "채용 전형", "전형절차", "채용절차",
        "근무 조건", "근무환경", "지원 안내", "지원방법",
        "필수 제출서류", "전형 안내",
        "지원시 참고사항", "지원 전 확인해주세요!",
        "이력서 작성 방법", "근무 위치 안내",
        "채용조건", "고용조건", "유의사항",
        "원티드랩 더 자세히 확인하기",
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

# Informal qualification headings of the Wanted source.
# A current technology stack is not itself an applicant requirement.
CANDIDATE_HEADINGS = {
    heading_key("이런 분을 찾고 있어요"),
    heading_key("이런 분과 함께하고 싶어요"),
    heading_key("저희는 이런 분을 찾고 있어요"),
    heading_key("이런 분을 찾고 있어요!"),
    heading_key("이런 분들과 함께 하고 싶어요"),
    heading_key("이런 분을 찾고 있습니다"),
    heading_key("이런 분과 잘 맞아요"),
    heading_key("이런 분과 잘 맞아요!"),
    heading_key("우리는 이런 분을 찾습니다."),
    heading_key("이런 사람을 찾습니다"),
    heading_key("이런 분과 함께 하고 싶습니다"),
    heading_key("이런 분과 함께 일하고 싶습니다"),
    heading_key("우리는 이런 동료를 찾아요"),
}
STACK_HEADINGS = {
    heading_key(value)
    for value in (
        "이런 기술 스택을 사용해요",
        "지금 우리가 쓰는 기술",
        "토스뱅크가 사용하는 툴",
        "토스플레이스에서 사용하는 기술",
    )
}
# Generic stack/environment labels may be mandatory inside qualifications.
AMBIGUOUS_STACK_HEADINGS = {
    heading_key("기술 스택"), heading_key("개발 환경"),
    heading_key("Tech stack"), heading_key("사용기술"),
}


PREFIX = re.compile(r"^(?:#{1,6}\s+|[-*•]\s+|[0-9]+[.)]\s*)")


def inspect_heading(line, *, qualification_context="other"):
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

    key = heading_key(title)
    section = HEADING_TYPES.get(key)
    if key in CANDIDATE_HEADINGS:
        # Never promote a preferred subsection into a required one.
        if qualification_context in ("required", "preferred"):
            section = qualification_context
        else:
            # Outside a known qualification section, keep it for review.
            return "other", "", True
    if key in STACK_HEADINGS:
        return "stack", "", False
    if key in AMBIGUOUS_STACK_HEADINGS:
        # Existing stack description outside requirements is not a requirement.
        # Inside qualifications the title alone is insufficient evidence.
        return "other", "", qualification_context in ("required", "preferred")

    if section is not None:
        return section, inline.strip() if separator else "", False

    # 인식하지 못한 명시적 제목은 구역을 끊고 검토 대상으로 남긴다.
    if markdown_heading or bracket_heading:
        return "other", "", True

    return None, "", False


# An observed outer section title, not an arbitrary decorated subtitle.
NON_QUALIFICATION_ANCHORS = {
    heading_key(value)
    for value in (
        "포지션 상세", "회사 소개", "팀 소개",
        "주요업무", "담당업무", "업무내용",
        "Responsibilities", "About us", "About the role",
        "혜택 및 복지", "복리후생", "Benefits",
        "채용 전형", "전형절차", "채용절차",
        "근무 조건", "근무환경", "지원 안내", "지원방법",
    )
}

# Unclassified heading text with a possible qualification/condition meaning
# must still require review, even in a known non-qualification outer scope.
POTENTIAL_QUALIFICATION = re.compile(
    r"자격|요건|필수|우대|역량|경험|경력|학력|학위|능력|조건|대상|"
    r"이런분|이런사람|이런동료|찾고|찾습니다|맞지|환영|"
    r"요구|기준|레벨|지원서|이력서|지원자|"
    r"기타|참고|안내|유의|확인|채용정보|"
    r"engineer|developer|qualification|requirement|eligib|must|preferred",
    re.IGNORECASE,
)


def explicit_other_anchor(line):
    title = line.strip().replace("：", ":").partition(":")[0].strip()
    if PREFIX.match(title) or title.startswith("["):
        return False
    return heading_key(title) in NON_QUALIFICATION_ANCHORS


def possible_qualification_heading(line):
    key = heading_key(line).replace("\u200b", "")
    return bool(POTENTIAL_QUALIFICATION.search(key))


def split_job_sections(text):
    """구역 내용을 순서대로 보존하고 인식 결과를 함께 반환한다."""
    if not isinstance(text, str):
        raise TypeError("raw_text must be a string")

    contents = {"required": [], "preferred": []}
    counts = {"required": 0, "preferred": 0}
    boundaries = []
    unknown_headings = []
    blocking_unknown_headings = []
    nonqualification_unknown_headings = []
    current = "other"
    qualification_context = "other"
    trusted_other_scope = False

    for line_number, line in enumerate(text.splitlines(), start=1):
        section, inline, unknown = inspect_heading(
            line, qualification_context=qualification_context
        )

        if section is not None:
            context_before = qualification_context
            if unknown:
                # The unknown subsection body must not be extracted, and must
                # not erase its enclosing context for the next subtitle.
                entry = {
                    "line_number": line_number,
                    "heading": line,
                    "qualification_context": context_before,
                    "trusted_other_scope": trusted_other_scope,
                }
                unknown_headings.append(entry)
                if (trusted_other_scope and context_before == "other"
                        and not possible_qualification_heading(line)):
                    nonqualification_unknown_headings.append(entry)
                else:
                    blocking_unknown_headings.append(entry)
                section = "other"
            elif section == "stack":
                # Stack description is not an applicant requirement.
                section = "other"
            elif section in contents:
                qualification_context = section
                trusted_other_scope = False
            elif explicit_other_anchor(line):
                qualification_context = "other"
                trusted_other_scope = True
            # Other nested known headings terminate collection but do not
            # invent an outer boundary or erase a qualification context.
            current = section
            boundaries.append({
                "line_number": line_number,
                "section": section,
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
        "blocking_unknown_headings": blocking_unknown_headings,
        "nonqualification_unknown_headings": nonqualification_unknown_headings,
    }
