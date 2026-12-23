"""채용 공고 데이터셋 Manifest의 무결성을 검증한다."""

import hashlib
import json
import re

from dataclasses import dataclass
from pathlib import Path

from data.common.job_schema import (
    DATASET_PURPOSES,
    DATA_ORIGINS,
)


# 1. Manifest 전용 예외
class JobManifestError(ValueError):
    """Manifest 또는 입력 파일의 검증 실패."""


# 2. 검증된 입력 파일 메타데이터
@dataclass(frozen=True)
class VerifiedJobInput:
    csv_path: Path
    dataset_version: str
    dataset_purpose: str
    data_origin: str
    row_count: int
    sha256: str
    manifest_sha256: str


# 3. 파일 SHA256 계산
def calculate_sha256(path: str | Path) -> str:

    digest = hashlib.sha256()

    with Path(path).open("rb") as file:

        for chunk in iter(
            lambda: file.read(1024 * 1024),
            b"",
        ):
            digest.update(chunk)

    return digest.hexdigest()


# 4. Manifest 및 입력 파일 검증
def verify_job_input(
    manifest_path: str | Path,
    csv_path: str | Path,
    *,
    expected_manifest_sha256: str,
    expected_dataset_version: str,
    expected_dataset_purpose: str,
) -> VerifiedJobInput:

    manifest_path = Path(manifest_path)
    csv_path = Path(csv_path)

    try:

        # 4-1. Manifest 자체의 무결성 확인
        manifest_bytes = manifest_path.read_bytes()

        manifest_digest = hashlib.sha256(
            manifest_bytes
        ).hexdigest()

        if manifest_digest != expected_manifest_sha256:
            raise JobManifestError(
                "Manifest SHA256 mismatch"
            )

        manifest = json.loads(
            manifest_bytes.decode("utf-8-sig")
        )

        if not isinstance(manifest, dict):
            raise JobManifestError(
                "Manifest must be a JSON object"
            )

        schema_version = manifest.get("schema_version")

        if type(schema_version) is not int or schema_version != 1:
            raise JobManifestError(
                "Unsupported dataset manifest schema version"
            )

        if manifest.get("simulated_collection") is not False:
            raise JobManifestError(
                "Simulated collection is not supported"
            )

        # 4-2. 데이터셋 메타데이터 확인
        if expected_dataset_purpose not in DATASET_PURPOSES:
            raise JobManifestError(
                "Unsupported dataset purpose"
            )

        if (
            manifest["dataset_version"]
            != expected_dataset_version
        ):
            raise JobManifestError(
                "Dataset version mismatch"
            )

        if (
            manifest["dataset_purpose"]
            != expected_dataset_purpose
        ):
            raise JobManifestError(
                "Dataset purpose mismatch"
            )

        if manifest["data_origin"] not in DATA_ORIGINS:
            raise JobManifestError(
                "Unsupported data origin"
            )

        if manifest["service_import_approved"] is not False:
            raise JobManifestError(
                "Unexpected service import approval"
            )

        # 4-3. 입력 파일의 위치 확인
        if (
            csv_path.resolve().parent
            != manifest_path.resolve().parent
        ):
            raise JobManifestError(
                "CSV must belong to the manifest directory"
            )

        # 4-4. Manifest에 등록된 입력 파일 검색
        matches = [
            item
            for item in manifest["files"]
            if item["filename"] == csv_path.name
        ]

        if len(matches) != 1:
            raise JobManifestError(
                "CSV must have exactly one manifest entry"
            )

        entry = matches[0]

        # 4-5. 파일 메타데이터 타입 검증
        row_count = entry["row_count"]
        size_bytes = entry["size_bytes"]
        expected_digest = entry["sha256"]

        if type(row_count) is not int or row_count <= 0:
            raise JobManifestError(
                "Invalid manifest row count"
            )

        if type(size_bytes) is not int or size_bytes <= 0:
            raise JobManifestError(
                "Invalid manifest file size"
            )

        if not isinstance(expected_digest, str):
            raise JobManifestError(
                "Invalid SHA256 type"
            )

        if not re.fullmatch(
            r"[0-9a-f]{64}",
            expected_digest,
        ):
            raise JobManifestError(
                "Invalid SHA256 format"
            )

        # 4-6. 실제 CSV 무결성 확인
        if csv_path.stat().st_size != size_bytes:
            raise JobManifestError(
                "CSV file size mismatch"
            )

        actual_digest = calculate_sha256(csv_path)

        if actual_digest != expected_digest:
            raise JobManifestError(
                "CSV SHA256 mismatch"
            )

        return VerifiedJobInput(
            csv_path=csv_path.resolve(),
            dataset_version=expected_dataset_version,
            dataset_purpose=expected_dataset_purpose,
            data_origin=manifest["data_origin"],
            row_count=row_count,
            sha256=actual_digest,
            manifest_sha256=manifest_digest,
        )

    except JobManifestError:
        raise

    except (
        OSError,
        ValueError,
        TypeError,
        KeyError,
        AttributeError,
    ) as error:

        raise JobManifestError(
            f"Invalid job manifest: {error}"
        ) from error
