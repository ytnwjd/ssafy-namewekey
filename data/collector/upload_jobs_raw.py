"""검증된 채용 공고 Raw Batch를 HDFS에 적재한다."""

import argparse
import hashlib
import json
import re
import sys
import uuid

from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from data.common.job_schema import (
    RAW_ENVELOPE_FIELDS,
    validate_raw_payload,
)

from data.storage.hdfs_batch import (
    HdfsBatchClient,
    HdfsBatchError,
)


# 1. 적재 계약 상수
MANIFEST_FILENAME = "collection_manifest.json"
RAW_FILENAME = "jobs.jsonl"

BATCH_FILES = {
    MANIFEST_FILENAME,
    RAW_FILENAME,
}

COLLECTION_SCHEMA_VERSION = 1


class RawBatchUploadError(RuntimeError):
    """Raw Batch 검증 또는 적재 실패."""


# 2. 검증된 로컬 배치 데이터
@dataclass(frozen=True)
class VerifiedRawBatch:

    batch_id: str
    collected_date: str
    dataset_purpose: str
    row_count: int

    manifest_bytes: bytes
    raw_bytes: bytes

    manifest_sha256: str
    raw_sha256: str

    @property
    def hdfs_parent(self):

        prefix = (
            "/test/raw/jobs"
            if self.dataset_purpose == "test"
            else "/raw/jobs"
        )

        return (
            f"{prefix}/source=synthetic/"
            f"collected_date={self.collected_date}"
        )

    @property
    def hdfs_destination(self):

        return (
            f"{self.hdfs_parent}/"
            f"batch_id={self.batch_id}"
        )


# 3. 공통 검증 함수
def require(condition, message):

    if not condition:

        raise RawBatchUploadError(message)


def sha256(content):

    return hashlib.sha256(content).hexdigest()


def is_sha256(value):

    return (
        isinstance(value, str)
        and re.fullmatch(r"[0-9a-f]{64}", value)
        is not None
    )


def is_positive_integer(value):

    return type(value) is int and value > 0


# 4. 로컬 배치 검증
def verify_local_batch(
    batch_directory,
    *,
    expected_manifest_sha256,
):

    directory = Path(batch_directory)

    require(
        directory.is_dir(),
        "Batch directory does not exist",
    )

    require(
        not directory.is_symlink(),
        "Symbolic link directory is not allowed",
    )

    require(
        {item.name for item in directory.iterdir()}
        == BATCH_FILES,
        "Unexpected local batch artifacts",
    )

    manifest_path = directory / MANIFEST_FILENAME
    raw_path = directory / RAW_FILENAME

    for path in (manifest_path, raw_path):

        require(
            path.is_file() and not path.is_symlink(),
            "Invalid local batch file",
        )

    # 검증한 바이트를 그대로 업로드한다.
    manifest_bytes = manifest_path.read_bytes()
    raw_bytes = raw_path.read_bytes()

    manifest_digest = sha256(manifest_bytes)
    raw_digest = sha256(raw_bytes)

    require(
        is_sha256(expected_manifest_sha256),
        "Invalid expected manifest SHA256",
    )

    require(
        manifest_digest == expected_manifest_sha256,
        "Collection manifest SHA256 mismatch",
    )

    manifest = json.loads(
        manifest_bytes.decode("utf-8"),
    )

    require(
        isinstance(manifest, dict),
        "Invalid collection manifest",
    )

    require(
        type(manifest.get("schema_version")) is int
        and manifest["schema_version"]
        == COLLECTION_SCHEMA_VERSION,
        "Unsupported collection schema version",
    )

    require(
        manifest.get("status") == "complete",
        "Collection is not complete",
    )

    require(
        manifest.get("service_import_approved") is False,
        "Invalid service import approval",
    )

    require(
        manifest.get("data_origin") == "synthetic",
        "Unsupported data origin",
    )

    purpose = manifest.get("dataset_purpose")

    require(
        purpose in ("demo", "test"),
        "Invalid dataset purpose",
    )

    require(
        manifest.get("is_fixture") is (purpose == "test"),
        "Invalid fixture flag",
    )

    require(
        type(manifest.get("is_simulated_collection"))
        is bool,
        "Invalid simulation flag",
    )

    version = manifest.get("dataset_version")

    require(
        isinstance(version, str)
        and bool(version.strip()),
        "Invalid dataset version",
    )

    # 5. 배치 시간 및 KST 파티션 검증
    batch_id = manifest.get("batch_id")

    require(
        isinstance(batch_id, str)
        and re.fullmatch(
            r"[0-9]{8}T[0-9]{6}Z",
            batch_id,
        ) is not None,
        "Invalid batch ID",
    )

    batch_time = datetime.strptime(
        batch_id,
        "%Y%m%dT%H%M%SZ",
    )

    ingested_at = manifest.get("ingested_at")

    require(
        isinstance(ingested_at, str)
        and ingested_at.endswith("Z"),
        "Invalid ingestion timestamp",
    )

    ingestion_time = datetime.fromisoformat(
        ingested_at[:-1] + "+00:00",
    )

    require(
        ingestion_time.strftime("%Y%m%dT%H%M%SZ")
        == batch_id,
        "Batch timestamp mismatch",
    )

    require(
        manifest.get("reference_timezone")
        == "Asia/Seoul",
        "Invalid reference timezone",
    )

    collected_date = ingestion_time.astimezone(
        ZoneInfo("Asia/Seoul"),
    ).date().isoformat()

    require(
        manifest.get("collected_date")
        == collected_date,
        "Collection date mismatch",
    )

    require(
        directory.name == f"batch_id={batch_id}",
        "Local batch directory mismatch",
    )

    # 6. 입력 및 출력 Manifest 검증
    input_info = manifest.get("input")
    output_info = manifest.get("output")

    require(
        isinstance(input_info, dict)
        and isinstance(output_info, dict),
        "Invalid manifest file metadata",
    )

    require(
        is_sha256(input_info.get("sha256"))
        and is_sha256(input_info.get("manifest_sha256")),
        "Invalid source artifact SHA256",
    )

    source_filename = input_info.get("filename")

    require(
        isinstance(source_filename, str)
        and source_filename.endswith(".csv")
        and "/" not in source_filename
        and "\\" not in source_filename,
        "Invalid source filename",
    )

    require(
        output_info.get("filename") == RAW_FILENAME,
        "Invalid raw filename",
    )

    require(
        output_info.get("sha256") == raw_digest,
        "Raw JSONL SHA256 mismatch",
    )

    require(
        is_positive_integer(output_info.get("size_bytes"))
        and output_info["size_bytes"] == len(raw_bytes),
        "Raw JSONL size mismatch",
    )

    row_count = output_info.get("row_count")

    require(
        is_positive_integer(row_count)
        and is_positive_integer(input_info.get("row_count"))
        and input_info["row_count"] == row_count,
        "Manifest row count mismatch",
    )

    # 7. Raw Envelope 검증
    require(
        raw_bytes.endswith(b"\n"),
        "Missing final JSONL newline",
    )

    lines = raw_bytes.split(b"\n")[:-1]

    require(
        len(lines) == row_count,
        "Raw JSONL row count mismatch",
    )

    for row_number, line in enumerate(lines, start=1):

        record = json.loads(line.decode("utf-8"))

        require(
            isinstance(record, dict)
            and set(record) == set(RAW_ENVELOPE_FIELDS),
            f"Invalid envelope: row {row_number}",
        )

        require(
            type(record.get("schema_version")) is int
            and record["schema_version"] == 1,
            f"Invalid raw schema: row {row_number}",
        )

        require(
            type(record.get("input_row_number")) is int
            and record["input_row_number"] == row_number,
            f"Invalid logical row number: {row_number}",
        )

        for field in (
            "dataset_version",
            "dataset_purpose",
            "data_origin",
            "batch_id",
            "ingested_at",
        ):

            require(
                record[field] == manifest[field],
                f"Envelope mismatch: {field}, "
                f"row {row_number}",
            )

        for field in (
            "is_fixture",
            "is_simulated_collection",
        ):

            require(
                record[field] is manifest[field],
                f"Envelope flag mismatch: {field}, "
                f"row {row_number}",
            )

        payload = record["payload"]

        validate_raw_payload(payload)

        require(
            record["source"] == "synthetic"
            and record["source"] == payload["source"],
            f"Invalid source: row {row_number}",
        )

        require(
            record["source_id"] == payload["source_id"],
            f"Source ID mismatch: row {row_number}",
        )

        require(
            record["source_file"] == source_filename,
            f"Source filename mismatch: row {row_number}",
        )

    return VerifiedRawBatch(
        batch_id=batch_id,
        collected_date=collected_date,
        dataset_purpose=purpose,
        row_count=row_count,
        manifest_bytes=manifest_bytes,
        raw_bytes=raw_bytes,
        manifest_sha256=manifest_digest,
        raw_sha256=raw_digest,
    )


# 8. HDFS Read-back 검증
def verify_remote_batch(client, directory, batch):

    entries = client.list_status(directory)

    require(
        len(entries) == len(BATCH_FILES)
        and {item.get("pathSuffix") for item in entries}
        == BATCH_FILES,
        "Unexpected remote batch artifacts",
    )

    expected_files = {
        RAW_FILENAME: batch.raw_bytes,
        MANIFEST_FILENAME: batch.manifest_bytes,
    }

    for filename, expected in expected_files.items():

        path = f"{directory}/{filename}"

        status = client.get_file_status(path)

        require(
            status is not None
            and status.get("type") == "FILE"
            and status.get("length") == len(expected),
            f"Remote file status mismatch: {filename}",
        )

        actual = client.read_file(path)

        require(
            actual == expected,
            f"Remote content mismatch: {filename}",
        )

        print(
            f"REMOTE_FILE_VERIFIED: {path} "
            f"SHA256={sha256(actual)}"
        )


# 9. HDFS 배치 적재
def upload_raw_batch(client, batch):

    parent = batch.hdfs_parent
    destination = batch.hdfs_destination

    token = uuid.uuid4().hex

    lock_path = (
        f"{parent}/.lock-{batch.batch_id}"
    )

    temporary = (
        f"{parent}/.tmp-{batch.batch_id}-{token}"
    )

    lock_content = json.dumps(
        {
            "batch_id": batch.batch_id,
            "owner_token": token,
            "manifest_sha256": batch.manifest_sha256,
        },
        sort_keys=True,
    ).encode("utf-8")

    lock_started = False
    lock_acquired = False
    temporary_started = False
    temporary_owned = False
    rename_started = False
    finalized = False
    recovery_required = False

    # 수동 복구에 필요한 정보를 기록한다.
    def report_recovery(reason):

        print(
            "RECOVERY_REQUIRED:",
            reason,
            file=sys.stderr,
        )

        print(
            "RECOVERY_DESTINATION:",
            destination,
            file=sys.stderr,
        )

        print(
            "RECOVERY_LOCK:",
            lock_path,
            file=sys.stderr,
        )

        print(
            "RECOVERY_TEMPORARY:",
            temporary,
            file=sys.stderr,
        )

        print(
            "RECOVERY_OWNER_TOKEN:",
            token,
            file=sys.stderr,
        )

        print(
            "RECOVERY_MANIFEST_SHA256:",
            batch.manifest_sha256,
            file=sys.stderr,
        )

    client.make_directory(parent)

    require(
        not client.exists(destination),
        "Destination batch already exists",
    )

    # 10. 배타적 Lock 획득
    try:

        lock_started = True

        client.create_file(
            lock_path,
            lock_content,
        )

        lock_acquired = True

        require(
            client.read_file(lock_path) == lock_content,
            "Batch lock ownership mismatch",
        )

        print("BATCH_LOCK_ACQUIRED:", lock_path)

        require(
            not client.exists(destination),
            "Destination batch already exists",
        )

        require(
            not client.exists(temporary),
            "Temporary directory already exists",
        )

        temporary_started = True

        client.make_directory(temporary)

        temporary_owned = True

        # 11. 원본 바이트 업로드
        client.create_file(
            f"{temporary}/{RAW_FILENAME}",
            batch.raw_bytes,
        )

        client.create_file(
            f"{temporary}/{MANIFEST_FILENAME}",
            batch.manifest_bytes,
        )

        # 12. 임시 배치 무결성 검증
        verify_remote_batch(
            client,
            temporary,
            batch,
        )

        require(
            client.read_file(lock_path) == lock_content,
            "Batch lock ownership lost",
        )

        require(
            not client.exists(destination),
            "Destination appeared before rename",
        )

        # 13. 최종 배치 확정
        rename_started = True

        client.rename(
            temporary,
            destination,
        )

        verify_remote_batch(
            client,
            destination,
            batch,
        )

        require(
            not client.exists(temporary),
            "Temporary directory still exists",
        )

        finalized = True

    except Exception:

        if rename_started:

            recovery_required = True

            report_recovery(
                "RENAME_OR_FINAL_VERIFICATION_FAILED"
            )

        elif temporary_started and not temporary_owned:

            recovery_required = True

            report_recovery(
                "TEMPORARY_CREATION_UNCONFIRMED"
            )

        elif lock_started and not lock_acquired:

            recovery_required = True

            report_recovery(
                "LOCK_CREATION_UNCONFIRMED"
            )

        raise

    finally:

        # 14. 확정 전 실패 또는 정상 종료 시 자원 정리
        if (
            lock_acquired
            and not recovery_required
            and (not rename_started or finalized)
        ):

            try:

                require(
                    client.read_file(lock_path)
                    == lock_content,
                    "Cannot clean up another owner's lock",
                )

                if (
                    temporary_owned
                    and not finalized
                    and client.exists(temporary)
                ):

                    client.delete(
                        temporary,
                        recursive=True,
                    )

                client.delete(
                    lock_path,
                    recursive=False,
                )

                print("BATCH_LOCK_RELEASED:", lock_path)

            except Exception as cleanup_error:

                report_recovery(
                    "CLEANUP_FAILED"
                )

                print(
                    "CLEANUP_FAILED:",
                    str(cleanup_error),
                    file=sys.stderr,
                )

                raise RawBatchUploadError(
                    "Manual recovery required"
                ) from cleanup_error

    print("HDFS_BATCH_FINALIZED:", destination)

    return destination


# 15. CLI 실행
def main():

    parser = argparse.ArgumentParser(
        description="Upload verified Raw Job Batch to HDFS",
    )

    parser.add_argument(
        "--batch-dir",
        required=True,
    )

    parser.add_argument(
        "--manifest-sha256",
        required=True,
    )

    parser.add_argument(
        "--namenode-url",
        default="http://namenode:9870",
    )

    parser.add_argument(
        "--hdfs-user",
        default="hadoop",
    )

    parser.add_argument(
        "--dry-run",
        action="store_true",
    )

    args = parser.parse_args()

    try:

        batch = verify_local_batch(
            args.batch_dir,
            expected_manifest_sha256=args.manifest_sha256,
        )

        print("LOCAL_BATCH_VERIFIED")
        print("BATCH_ID:", batch.batch_id)
        print("ROW_COUNT:", batch.row_count)
        print("RAW_SHA256:", batch.raw_sha256)
        print("MANIFEST_SHA256:", batch.manifest_sha256)
        print("HDFS_DESTINATION:", batch.hdfs_destination)

        if args.dry_run:

            print("DRY_RUN_COMPLETE")
            return 0

        with HdfsBatchClient(
            base_url=args.namenode_url,
            user=args.hdfs_user,
        ) as client:

            upload_raw_batch(client, batch)

        print("HDFS_RAW_BATCH_UPLOAD_COMPLETE")

        return 0

    except (
        RawBatchUploadError,
        HdfsBatchError,
        OSError,
        ValueError,
        TypeError,
        KeyError,
    ) as error:

        print(
            f"UPLOAD_FAILED: {error}",
            file=sys.stderr,
        )

        return 1


if __name__ == "__main__":

    raise SystemExit(main())
