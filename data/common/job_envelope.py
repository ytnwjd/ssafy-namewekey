"""채용 공고 Raw Envelope를 생성한다."""

import re

from dataclasses import dataclass
from datetime import datetime, timezone

from data.common.job_schema import (
    RAW_SCHEMA_VERSION,
    RAW_ENVELOPE_FIELDS,
    DATASET_PURPOSES,
    DATA_ORIGINS,
    SUPPORTED_SOURCES,
    validate_raw_payload,
)


# 1. 배치 메타데이터 정의
@dataclass(frozen=True)
class JobBatchMetadata:

    dataset_version: str
    dataset_purpose: str
    data_origin: str
    is_simulated_collection: bool
    batch_id: str
    ingested_at: str
    source_file: str

    def __post_init__(self):

        if self.dataset_purpose not in DATASET_PURPOSES:
            raise ValueError(
                "Invalid dataset purpose"
            )

        if self.data_origin not in DATA_ORIGINS:
            raise ValueError(
                "Unsupported data origin"
            )

        if type(self.is_simulated_collection) is not bool:
            raise TypeError(
                "Simulation flag must be boolean"
            )

        if self.is_simulated_collection:
            raise ValueError(
                "Simulated collection is not supported"
            )

        if not re.fullmatch(
            r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}",
            self.dataset_version,
        ):
            raise ValueError(
                "Invalid dataset version"
            )

        # 배치 ID는 UTC 날짜 및 시각으로 구성한다.
        if not re.fullmatch(
            r"[0-9]{8}T[0-9]{6}Z",
            self.batch_id,
        ):
            raise ValueError(
                "Invalid batch ID format"
            )

        datetime.strptime(
            self.batch_id,
            "%Y%m%dT%H%M%SZ",
        )

        # 유입 시각은 UTC ISO8601 형식으로 제한한다.
        if not re.fullmatch(
            r"[0-9]{4}-[0-9]{2}-[0-9]{2}"
            r"T[0-9]{2}:[0-9]{2}:[0-9]{2}"
            r"(?:\.[0-9]{1,6})?Z",
            self.ingested_at,
        ):
            raise ValueError(
                "ingested_at must be UTC ISO8601"
            )

        datetime.fromisoformat(
            self.ingested_at.replace(
                "Z",
                "+00:00",
            )
        )

        # 경로가 아닌 파일명만 허용한다.
        if (
            not self.source_file
            or "/" in self.source_file
            or "\\" in self.source_file
            or self.source_file in {".", ".."}
            or not self.source_file.endswith(".csv")
        ):
            raise ValueError(
                "Invalid source filename"
            )


# 2. UTC 배치 시각 생성
def create_batch_time() -> tuple[str, str]:

    now = datetime.now(timezone.utc)

    batch_id = now.strftime(
        "%Y%m%dT%H%M%SZ"
    )

    ingested_at = now.isoformat(
        timespec="milliseconds"
    ).replace("+00:00", "Z")

    return batch_id, ingested_at


# 3. Raw Envelope 생성
def build_raw_envelope(
    payload: dict[str, str],
    input_row_number: int,
    metadata: JobBatchMetadata,
) -> dict:

    validate_raw_payload(payload)

    if payload["source"] not in SUPPORTED_SOURCES:
        raise ValueError(
            "Unsupported job source"
        )

    if (
        type(input_row_number) is not int
        or input_row_number <= 0
    ):
        raise ValueError(
            "Invalid logical row number"
        )

    envelope = {
        "schema_version": RAW_SCHEMA_VERSION,

        "source": payload["source"],
        "source_id": payload["source_id"],

        "data_origin": metadata.data_origin,
        "dataset_purpose": metadata.dataset_purpose,
        "dataset_version": metadata.dataset_version,

        "is_fixture": (
            metadata.dataset_purpose == "test"
        ),

        "is_simulated_collection":
            metadata.is_simulated_collection,

        "batch_id": metadata.batch_id,
        "ingested_at": metadata.ingested_at,

        "source_file": metadata.source_file,
        "input_row_number": input_row_number,

        # 호출자가 원본 dict를 변경해도
        # 생성된 Envelope에는 영향을 주지 않는다.
        "payload": dict(payload),
    }

    if tuple(envelope) != RAW_ENVELOPE_FIELDS:
        raise RuntimeError(
            "Raw envelope schema mismatch"
        )

    return envelope
