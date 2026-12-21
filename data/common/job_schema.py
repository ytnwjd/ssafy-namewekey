"""채용 공고 데이터 파이프라인의 공통 입력 계약을 정의한다.

Collector는 원본 문자열을 보존하고,
Spark는 의미 검증 및 타입 정규화를 수행한다.
"""

from typing import Mapping


# 1. 스키마 버전
RAW_SCHEMA_VERSION = 1


# 2. 지원 데이터 출처
SUPPORTED_SOURCES = frozenset({
    "synthetic",
})

DATA_ORIGINS = frozenset({
    "synthetic",
    "real",
})

DATASET_PURPOSES = frozenset({
    "demo",
    "test",
})


# 3. 원본 CSV 컬럼 및 순서
RAW_CSV_COLUMNS = (
    "source",
    "source_id",
    "url",
    "company_name_raw",
    "title",
    "location",
    "employment_type",
    "experience",
    "career_min",
    "career_max",
    "education",
    "salary_text",
    "posting_start_date",
    "posting_end_date",
    "is_always_open",
    "source_job_codes",
    "keywords",
    "collected_at",
    "raw_text",
)


# 4. 의미 검증 단계에서 확인할 필수 필드
RAW_REQUIRED_FIELDS = frozenset({
    "source",
    "source_id",
    "url",
    "company_name_raw",
    "title",
    "collected_at",
    "raw_text",
})


# 5. 서비스 직군
JOB_ROLES = frozenset({
    "backend",
    "frontend",
    "mobile",
    "data",
    "ai",
    "devops",
})


# 6. 정규화된 경력 유형
CAREER_TYPES = frozenset({
    "new",
    "experienced",
    "any",
})


# 7. Null 표현 후보
# 모든 문자열 필드에 일괄 적용하지 않는다.
# Spark 정제 단계에서 필드별로 처리한다.
NULL_MARKERS = frozenset({
    "",
    "null",
    "none",
    "nan",
    "n/a",
})


# 8. Raw Envelope 필드
RAW_ENVELOPE_FIELDS = (
    "schema_version",
    "source",
    "source_id",
    "data_origin",
    "dataset_purpose",
    "dataset_version",
    "is_fixture",
    "is_simulated_collection",
    "batch_id",
    "ingested_at",
    "source_file",
    "input_row_number",
    "payload",
)


# 9. 서비스 정책 처리 상태
WRITE_CANDIDATE_STATUSES = frozenset({
    "accept",
    "normalize",
    "upsert",
})

NO_ADDITIONAL_WRITE_STATUSES = frozenset({
    "deduplicate",
    "skip_stale",
})

EXCLUDED_STATUSES = frozenset({
    "policy_pending",
    "quarantine",
    "reject",
})

PROCESSING_STATUSES = (
    WRITE_CANDIDATE_STATUSES
    | NO_ADDITIONAL_WRITE_STATUSES
    | EXCLUDED_STATUSES
)


# 10. CSV 헤더 구조 검증
def validate_csv_header(columns):
    """CSV 컬럼 이름과 순서가 입력 계약과 일치하는지 검증한다."""

    if columns is None:
        raise ValueError("CSV header is missing")

    actual = tuple(columns)

    if len(actual) != len(set(actual)):
        raise ValueError("Duplicate CSV columns")

    if actual != RAW_CSV_COLUMNS:
        missing = [
            name for name in RAW_CSV_COLUMNS
            if name not in actual
        ]

        unexpected = [
            name for name in actual
            if name not in RAW_CSV_COLUMNS
        ]

        raise ValueError(
            "CSV header mismatch: "
            f"missing={missing}, "
            f"unexpected={unexpected}, "
            "expected column order must be preserved"
        )


# 11. Raw Payload 구조 검증
def validate_raw_payload(payload: Mapping):
    """원본 필드의 존재 여부와 문자열 타입만 검증한다.

    빈 문자열, 잘못된 날짜, 지원하지 않는 출처 등은
    이 단계에서 의미적으로 검증하지 않는다.
    """

    if not isinstance(payload, Mapping):
        raise TypeError("Payload must be a mapping")

    expected = set(RAW_CSV_COLUMNS)
    actual = set(payload.keys())

    if actual != expected:
        raise ValueError(
            "Payload fields do not match raw schema"
        )

    for field in RAW_CSV_COLUMNS:
        if not isinstance(payload[field], str):
            raise TypeError(
                f"Raw field must be a string: {field}"
            )
