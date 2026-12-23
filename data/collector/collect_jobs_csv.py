"""검증된 채용 공고 CSV를 Raw JSONL 배치로 수집한다.

원본 데이터의 의미 검증 및 정규화는 수행하지 않는다.
검증을 완료한 배치만 최종 출력 경로에 저장한다.
"""

import argparse
import hashlib
import json
import shutil
import sys
import tempfile

from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from data.collector.job_manifest import (
    calculate_sha256,
    verify_job_input,
)

from data.collector.sources.csv_source import (
    read_csv_records,
)

from data.common.job_envelope import (
    JobBatchMetadata,
    build_raw_envelope,
    create_batch_time,
)


from data.common.job_schema import SUPPORTED_SOURCES


# 1. Collector 상수
COLLECTION_SCHEMA_VERSION = 1
DATASET_MANIFEST_SCHEMA_VERSION = 1

REFERENCE_TIMEZONE = "Asia/Seoul"

JOB_SOURCE = "wanted"

if SUPPORTED_SOURCES != frozenset({JOB_SOURCE}):
    raise RuntimeError(
        "Collector source policy mismatch"
    )

RAW_FILENAME = "jobs.jsonl"
MANIFEST_FILENAME = "collection_manifest.json"


# 2. Collector 전용 예외
class JobCollectionError(ValueError):
    """채용 공고 CSV 수집 과정에서 발생한 검증 오류."""


# 3. 검증된 Manifest의 추가 메타데이터 읽기
def read_manifest_metadata(
    manifest_path: Path,
    expected_sha256: str,
) -> dict:

    content = manifest_path.read_bytes()

    actual_sha256 = hashlib.sha256(
        content
    ).hexdigest()

    if actual_sha256 != expected_sha256:
        raise JobCollectionError(
            "Manifest changed during collection"
        )

    manifest = json.loads(
        content.decode("utf-8-sig")
    )

    if not isinstance(manifest, dict):
        raise JobCollectionError(
            "Manifest must be a JSON object"
        )

    schema_version = manifest.get("schema_version")

    if (
        type(schema_version) is not int
        or schema_version
        != DATASET_MANIFEST_SCHEMA_VERSION
    ):
        raise JobCollectionError(
            "Unsupported dataset manifest schema version"
        )

    simulated = manifest.get("simulated_collection")

    if type(simulated) is not bool:
        raise JobCollectionError(
            "Manifest simulation flag must be boolean"
        )

    if simulated:
        raise JobCollectionError(
            "Simulated collection is not supported"
        )

    if manifest.get("service_import_approved") is not False:
        raise JobCollectionError(
            "Unexpected service import approval"
        )

    return manifest


# 4. Batch Metadata 생성
def create_metadata(
    verified,
    manifest: dict,
    batch_id: str | None,
    ingested_at: str | None,
) -> JobBatchMetadata:

    # 명시적 배치 시각은 두 값 모두 전달해야 한다.
    if (batch_id is None) != (ingested_at is None):
        raise JobCollectionError(
            "batch_id and ingested_at must be provided together"
        )

    if batch_id is None:
        batch_id, ingested_at = create_batch_time()

    metadata = JobBatchMetadata(
        dataset_version=verified.dataset_version,
        dataset_purpose=verified.dataset_purpose,
        data_origin=verified.data_origin,
        is_simulated_collection=manifest[
            "simulated_collection"
        ],
        batch_id=batch_id,
        ingested_at=ingested_at,
        source_file=verified.csv_path.name,
    )

    # Batch ID와 유입 시각의 UTC 초 단위 일치 확인
    ingestion_time = datetime.fromisoformat(
        metadata.ingested_at.replace(
            "Z",
            "+00:00",
        )
    )

    expected_batch_id = ingestion_time.strftime(
        "%Y%m%dT%H%M%SZ"
    )

    if metadata.batch_id != expected_batch_id:
        raise JobCollectionError(
            "Batch ID does not match ingestion time"
        )

    return metadata


# 5. KST 수집 날짜 계산
def get_collected_date(
    ingested_at: str,
) -> str:

    ingestion_time = datetime.fromisoformat(
        ingested_at.replace(
            "Z",
            "+00:00",
        )
    )

    return ingestion_time.astimezone(
        ZoneInfo(REFERENCE_TIMEZONE)
    ).date().isoformat()


# 6. 최종 출력 디렉터리 계산
def get_batch_directory(
    output_root: Path,
    metadata: JobBatchMetadata,
    collected_date: str,
) -> Path:

    # 테스트 데이터는 발표용 Raw 경로와 분리한다.
    if metadata.dataset_purpose == "test":
        output_root = output_root / "test"

    return (
        output_root
        / "raw"
        / "jobs"
        / f"source={JOB_SOURCE}"
        / f"collected_date={collected_date}"
        / f"batch_id={metadata.batch_id}"
    )


# 7. Raw JSONL 파일 생성
def write_raw_jsonl(
    path: Path,
    records,
    metadata: JobBatchMetadata,
) -> int:

    row_count = 0

    with path.open(
        mode="x",
        encoding="utf-8",
        newline="\n",
    ) as file:

        for record in records:

            envelope = build_raw_envelope(
                payload=record.payload,
                input_row_number=record.input_row_number,
                metadata=metadata,
            )

            serialized = json.dumps(
                envelope,
                ensure_ascii=False,
                separators=(",", ":"),
                allow_nan=False,
            )

            file.write(serialized + "\n")

            row_count += 1

    return row_count


# 8. 저장된 JSONL 역직렬화 검증
def verify_raw_jsonl(
    path: Path,
    records,
    metadata: JobBatchMetadata,
) -> int:

    row_count = 0

    with path.open(
        mode="r",
        encoding="utf-8",
        newline="",
    ) as file:

        for line_number, line in enumerate(
            file,
            start=1,
        ):

            if line_number > len(records):
                raise JobCollectionError(
                    "Unexpected additional JSONL record"
                )

            if not line.endswith("\n"):
                raise JobCollectionError(
                    "Incomplete JSONL record"
                )

            actual = json.loads(line)

            record = records[line_number - 1]

            expected = build_raw_envelope(
                payload=record.payload,
                input_row_number=record.input_row_number,
                metadata=metadata,
            )

            if actual != expected:
                raise JobCollectionError(
                    f"JSONL round-trip mismatch: "
                    f"record={line_number}"
                )

            row_count += 1

    if row_count != len(records):
        raise JobCollectionError(
            "JSONL record count mismatch"
        )

    return row_count


# 9. Collection Manifest 생성
def build_collection_manifest(
    verified,
    metadata: JobBatchMetadata,
    collected_date: str,
    raw_path: Path,
    row_count: int,
) -> dict:

    return {
        "schema_version": COLLECTION_SCHEMA_VERSION,

        "dataset_version": metadata.dataset_version,
        "dataset_purpose": metadata.dataset_purpose,
        "data_origin": metadata.data_origin,

        "is_fixture": (
            metadata.dataset_purpose == "test"
        ),

        "is_simulated_collection":
            metadata.is_simulated_collection,

        "batch_id": metadata.batch_id,
        "ingested_at": metadata.ingested_at,

        "collected_date": collected_date,
        "reference_timezone": REFERENCE_TIMEZONE,

        "input": {
            "filename": verified.csv_path.name,
            "sha256": verified.sha256,
            "manifest_sha256": verified.manifest_sha256,
            "row_count": verified.row_count,
        },

        "output": {
            "filename": RAW_FILENAME,
            "sha256": calculate_sha256(raw_path),
            "size_bytes": raw_path.stat().st_size,
            "row_count": row_count,
        },

        "status": "complete",
        "service_import_approved": False,
    }


# 10. CSV 수집 실행
def collect_jobs_csv(
    *,
    csv_path: str | Path,
    manifest_path: str | Path,
    expected_manifest_sha256: str,
    dataset_version: str,
    dataset_purpose: str,
    output_root: str | Path,
    batch_id: str | None = None,
    ingested_at: str | None = None,
) -> Path:

    manifest_path = Path(manifest_path).resolve()
    output_root = Path(output_root).resolve()

    # 10-1. Manifest 및 입력 파일 검증
    verified = verify_job_input(
        manifest_path=manifest_path,
        csv_path=csv_path,
        expected_manifest_sha256=expected_manifest_sha256,
        expected_dataset_version=dataset_version,
        expected_dataset_purpose=dataset_purpose,
    )

    manifest = read_manifest_metadata(
        manifest_path,
        verified.manifest_sha256,
    )

    # 10-2. 원본 CSV 구조 및 레코드 수 검증
    records = read_csv_records(
        verified.csv_path
    )

    if len(records) != verified.row_count:
        raise JobCollectionError(
            "CSV record count does not match manifest"
        )

    if (
        calculate_sha256(verified.csv_path)
        != verified.sha256
    ):
        raise JobCollectionError(
            "CSV changed during parsing"
        )

    # 10-3. 배치 메타데이터 생성
    metadata = create_metadata(
        verified,
        manifest,
        batch_id,
        ingested_at,
    )

    collected_date = get_collected_date(
        metadata.ingested_at
    )

    final_directory = get_batch_directory(
        output_root,
        metadata,
        collected_date,
    )

    parent = final_directory.parent

    parent.mkdir(
        parents=True,
        exist_ok=True,
    )

    # 10-4. 동일 배치의 동시 실행 방지
    lock_directory = (
        parent / f".lock-{metadata.batch_id}"
    )

    try:
        lock_directory.mkdir(exist_ok=False)

    except FileExistsError as error:
        raise JobCollectionError(
            f"Batch is locked: {metadata.batch_id}"
        ) from error

    temporary_directory = None

    try:

        if final_directory.exists():
            raise JobCollectionError(
                f"Batch already exists: {metadata.batch_id}"
            )

        # 10-5. 최종 경로와 동일한 부모에 임시 저장
        temporary_directory = Path(
            tempfile.mkdtemp(
                prefix=f".tmp-{metadata.batch_id}-",
                dir=parent,
            )
        )

        raw_path = (
            temporary_directory / RAW_FILENAME
        )

        written_count = write_raw_jsonl(
            raw_path,
            records,
            metadata,
        )

        verified_count = verify_raw_jsonl(
            raw_path,
            records,
            metadata,
        )

        if not (
            written_count
            == verified_count
            == verified.row_count
        ):
            raise JobCollectionError(
                "Collection record count mismatch"
            )

        # 10-6. Collection Manifest 저장
        collection_manifest = build_collection_manifest(
            verified,
            metadata,
            collected_date,
            raw_path,
            verified_count,
        )

        output_manifest_path = (
            temporary_directory / MANIFEST_FILENAME
        )

        with output_manifest_path.open(
            mode="x",
            encoding="utf-8",
            newline="\n",
        ) as file:

            json.dump(
                collection_manifest,
                file,
                ensure_ascii=False,
                indent=2,
                allow_nan=False,
            )

            file.write("\n")

        # 10-7. 출력 Manifest 역직렬화 검증
        saved_manifest = json.loads(
            output_manifest_path.read_text(
                encoding="utf-8"
            )
        )

        if saved_manifest != collection_manifest:
            raise JobCollectionError(
                "Collection manifest round-trip mismatch"
            )

        if (
            calculate_sha256(raw_path)
            != saved_manifest["output"]["sha256"]
        ):
            raise JobCollectionError(
                "Output JSONL SHA256 mismatch"
            )

        # 10-8. 입력 파일의 최종 무결성 확인
        if (
            calculate_sha256(verified.csv_path)
            != verified.sha256
        ):
            raise JobCollectionError(
                "CSV changed during collection"
            )

        if (
            calculate_sha256(manifest_path)
            != verified.manifest_sha256
        ):
            raise JobCollectionError(
                "Manifest changed during collection"
            )

        # 10-9. 검증된 배치만 최종 경로로 확정
        if final_directory.exists():
            raise JobCollectionError(
                "Final batch directory already exists"
            )

        temporary_directory.rename(
            final_directory
        )

        temporary_directory = None

        return final_directory

    finally:

        # 실패 시 미완료 임시 파일을 정리한다.
        try:

            if (
                temporary_directory is not None
                and temporary_directory.exists()
            ):
                shutil.rmtree(
                    temporary_directory
                )

        finally:

            lock_directory.rmdir()


# 11. CLI 인자 정의
def parse_args(argv=None):

    parser = argparse.ArgumentParser(
        description=(
            "Collect verified job CSV data into Raw JSONL"
        )
    )

    parser.add_argument(
        "--input",
        required=True,
        type=Path,
    )

    parser.add_argument(
        "--manifest",
        required=True,
        type=Path,
    )

    parser.add_argument(
        "--manifest-sha256",
        required=True,
    )

    parser.add_argument(
        "--dataset-version",
        required=True,
    )

    parser.add_argument(
        "--dataset-purpose",
        required=True,
        choices=["demo", "test"],
    )

    parser.add_argument(
        "--output-root",
        required=True,
        type=Path,
    )

    parser.add_argument(
        "--batch-id",
    )

    parser.add_argument(
        "--ingested-at",
    )

    return parser.parse_args(argv)


# 12. CLI 진입점
def main(argv=None) -> int:

    args = parse_args(argv)

    try:

        final_directory = collect_jobs_csv(
            csv_path=args.input,
            manifest_path=args.manifest,
            expected_manifest_sha256=args.manifest_sha256,
            dataset_version=args.dataset_version,
            dataset_purpose=args.dataset_purpose,
            output_root=args.output_root,
            batch_id=args.batch_id,
            ingested_at=args.ingested_at,
        )

    except (
        ValueError,
        TypeError,
        OSError,
        KeyError,
    ) as error:

        print(
            f"COLLECTION_FAILED: {error}",
            file=sys.stderr,
        )

        return 1

    print("OUTPUT_DIRECTORY:", final_directory)

    print(
        "COLLECTION_MANIFEST:",
        final_directory / MANIFEST_FILENAME,
    )

    print("CSV_COLLECTION_COMPLETE")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
