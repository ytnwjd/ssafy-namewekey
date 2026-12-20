"""원본 경력 조건과 숫자 범위를 대조하고 정규화한다."""

import re


class JobCareerError(ValueError):
    """잘못되거나 모순된 경력 입력."""


class CareerPolicyPending(JobCareerError):
    """현재 모듈에서 임의로 해석하지 않는 조건."""


def parse_years(value):
    """빈 값은 None으로 보존하고 음이 아닌 정수만 허용한다."""
    if not isinstance(value, str):
        raise JobCareerError("CAREER_YEARS_MUST_BE_STRING")

    value = value.strip()

    if not value:
        return None

    if re.fullmatch(r"[0-9]+\.[0-9]+", value):
        raise CareerPolicyPending("FRACTIONAL_CAREER")

    if not re.fullmatch(r"[0-9]+", value):
        raise JobCareerError("INVALID_CAREER_YEARS")

    return int(value)


def normalize_job_career(payload):
    """정답을 읽지 않고 원본 조건에서 경력 정보를 계산한다."""
    raw = payload["experience"]

    if not isinstance(raw, str):
        raise JobCareerError("EXPERIENCE_MUST_BE_STRING")

    text = re.sub(r"\s+", " ", raw.strip())

    if not text:
        raise JobCareerError("EXPERIENCE_REQUIRED")

    if re.search(r"[0-9]+\.[0-9]+", text):
        raise CareerPolicyPending("FRACTIONAL_CAREER")

    minimum = parse_years(payload["career_min"])
    maximum = parse_years(payload["career_max"])

    if (
        minimum is not None
        and maximum is not None
        and minimum > maximum
    ):
        raise JobCareerError("CAREER_MIN_EXCEEDS_MAX")

    simple = {
        "신입": ("new", 0, 0),
        "신입 가능(인턴 경험 인정)": ("new", 0, None),
        "경력 무관": ("any", 0, None),
        "신입 이상": ("any", 0, None),
        "신입 및 경력 지원 가능": ("any", 0, None),
    }

    normalized = text

    if text in simple:
        career_type, expected_min, expected_max = simple[text]
    else:
        lower = re.fullmatch(r"경력\s*([0-9]+)년\s*이상", text)
        upper = re.fullmatch(r"경력\s*([0-9]+)년\s*이하", text)
        mixed = re.fullmatch(r"신입\s*~\s*경력\s*([0-9]+)년", text)
        ranged = re.fullmatch(
            r"경력\s*([0-9]+)\s*[~-]\s*([0-9]+)년",
            text,
        )

        if lower:
            expected_min = int(lower.group(1))
            expected_max = None
            normalized = f"경력 {expected_min}년 이상"
            career_type = "experienced" if expected_min > 0 else "any"
        elif upper:
            expected_min = 0
            expected_max = int(upper.group(1))
            normalized = f"경력 {expected_max}년 이하"
            career_type = "any"
        elif mixed:
            expected_min = 0
            expected_max = int(mixed.group(1))
            normalized = f"신입~경력 {expected_max}년"
            career_type = "any"
        elif ranged:
            expected_min = int(ranged.group(1))
            expected_max = int(ranged.group(2))
            normalized = f"경력 {expected_min}~{expected_max}년"
            career_type = "experienced" if expected_min > 0 else "any"
        else:
            raise CareerPolicyPending("UNSUPPORTED_CAREER_CONDITION")

    if expected_max is not None and expected_min > expected_max:
        raise JobCareerError("INVALID_EXPERIENCE_RANGE")

    # 원본 숫자 열을 텍스트 추론값으로 덮어쓰지 않는다.
    if (minimum, maximum) != (expected_min, expected_max):
        raise JobCareerError("CAREER_TEXT_NUMERIC_MISMATCH")

    return {
        "experience_raw": raw,
        "experience_normalized": normalized,
        "career_type": career_type,
        "career_min": minimum,
        "career_max": maximum,
        "new_graduate_eligible": minimum == 0,
    }
