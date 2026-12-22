"""채용 공고 CSV Collector의 통합 및 장애 처리 테스트."""

import csv
import hashlib
import json
import tempfile
import unittest

from pathlib import Path
from unittest.mock import patch

from data.collector.collect_jobs_csv import (
    JobCollectionError,
    collect_jobs_csv,
)

from data.collector.job_manifest import JobManifestError

from data.common.job_schema import RAW_CSV_COLUMNS


# 1. 테스트 클래스 및 독립 환경 구성
class CollectJobsCsvTests(unittest.TestCase):

    def setUp(self):

        self.temporary = tempfile.TemporaryDirectory()

        self.addCleanup(
            self.temporary.cleanup
        )

        self.root = Path(self.temporary.name)

        self.input_directory = self.root / "input"

        self.input_directory.mkdir()

        self.output_root = self.root / "output"

        self.csv_path = (
            self.input_directory / "jobs.csv"
        )

        self.manifest_path = (
            self.input_directory / "manifest.json"
        )

        self.batch_id = "20261219T084406Z"

        self.ingested_at = (
            "2026-12-19T08:44:06.399Z"
        )

        self.dataset_version = "collector_test_v001"

        self.dataset_purpose = "demo"

        # 원본 문자열 보존을 검증하기 위한 테스트 레코드
        self.payload = {
            field: ""
            for field in RAW_CSV_COLUMNS
        }

        self.payload.update({
            "source": "wanted",
            "source_id": "WANTED-TEST-000001",
            "url": "https://example.invalid/jobs/1",
            "company_name_raw": "테스트 기업",
            "title": "Python 백엔드 개발자",
            "location": "대전",
            "experience": "신입",
            "career_min": "0",
            "career_max": "0",
            "is_always_open": "false",
            "source_job_codes": "[]",
            "keywords": '["Python"]',
            "collected_at":
                "2026-12-19T08:00:00Z",
            "raw_text":
                '자격요건\nPython, "SQL" 활용 경험',
        })

        self.write_csv()

        self.manifest = {
            "schema_version": 1,
            "dataset_version": self.dataset_version,
            "dataset_purpose": self.dataset_purpose,
            "data_origin": "real",
            "simulated_collection": False,
            "service_import_approved": False,
            "files": [
                {
                    "filename": self.csv_path.name,
                    "row_count": 1,
                    "size_bytes":
                        self.csv_path.stat().st_size,
                    "sha256":
                        self.sha256(self.csv_path),
                },
            ],
        }

        self.write_manifest()

    # 2. 테스트 파일 생성 및 해시 계산
    @staticmethod
    def sha256(path):

        return hashlib.sha256(
            path.read_bytes()
        ).hexdigest()

    def write_csv(self):

        with self.csv_path.open(
            "w",
            encoding="utf-8-sig",
            newline="",
        ) as file:

            writer = csv.DictWriter(
                file,
                fieldnames=RAW_CSV_COLUMNS,
            )

            writer.writeheader()

            writer.writerow(self.payload)

    def write_manifest(self):

        self.manifest_path.write_text(
            json.dumps(
                self.manifest,
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )

        self.manifest_hash = self.sha256(
            self.manifest_path
        )

    def refresh_csv_manifest(self):

        self.manifest["files"][0].update({
            "size_bytes":
                self.csv_path.stat().st_size,
            "sha256":
                self.sha256(self.csv_path),
        })

        self.write_manifest()

    # 3. Collector 호출 공통 함수
    def collect(self, **overrides):

        arguments = {
            "csv_path": self.csv_path,
            "manifest_path": self.manifest_path,
            "expected_manifest_sha256":
                self.manifest_hash,
            "dataset_version": self.dataset_version,
            "dataset_purpose": self.dataset_purpose,
            "output_root": self.output_root,
            "batch_id": self.batch_id,
            "ingested_at": self.ingested_at,
        }

        arguments.update(overrides)

        return collect_jobs_csv(**arguments)

    # 4. 출력 경로 및 실패 후 상태 검사
    def expected_directory(
        self,
        collected_date="2026-12-19",
        purpose="demo",
        batch_id=None,
    ):

        root = self.output_root

        if purpose == "test":
            root = root / "test"

        return (
            root
            / "raw"
            / "jobs"
            / "source=wanted"
            / f"collected_date={collected_date}"
            / f"batch_id={batch_id or self.batch_id}"
        )

    def assert_no_published_batch(self):

        self.assertFalse(
            list(
                self.output_root.rglob("batch_id=*")
            )
        )

        self.assertFalse(
            list(
                self.output_root.rglob(".tmp-*")
            )
        )

        self.assertFalse(
            list(
                self.output_root.rglob(".lock-*")
            )
        )

    def read_output_manifest(self, directory):

        return json.loads(
            (
                directory / "collection_manifest.json"
            ).read_text(encoding="utf-8")
        )

    def read_output_records(self, directory):

        return [
            json.loads(line)
            for line in (
                directory / "jobs.jsonl"
            ).read_text(
                encoding="utf-8"
            ).splitlines()
        ]

    # C11. 동일 배치 재실행 시 기존 데이터 보존
    def test_duplicate_batch(self):

        directory = self.collect()

        original = {
            path.name: path.read_bytes()
            for path in directory.iterdir()
        }

        with self.assertRaisesRegex(
            JobCollectionError,
            "Batch already exists",
        ):

            self.collect()

        actual = {
            path.name: path.read_bytes()
            for path in directory.iterdir()
        }

        self.assertEqual(actual, original)

        self.assertFalse(
            list(directory.parent.glob(".lock-*"))
        )

        self.assertFalse(
            list(directory.parent.glob(".tmp-*"))
        )

    # C12. 신뢰되지 않은 Manifest 해시 거부
    def test_invalid_manifest_hash(self):

        with self.assertRaises(ValueError):

            self.collect(
                expected_manifest_sha256="0" * 64
            )

        self.assert_no_published_batch()

    # C13. 원본 CSV 변조 감지
    def test_modified_csv(self):

        # 파일 크기를 유지하면서 내용만 변경한다.
        content = self.csv_path.read_bytes()

        modified = content.replace(
            b"WANTED-TEST-000001",
            b"WANTED-TEST-000002",
        )

        self.assertNotEqual(content, modified)

        self.assertEqual(
            len(content),
            len(modified),
        )

        self.csv_path.write_bytes(modified)

        with self.assertRaises(ValueError):

            self.collect()

        self.assert_no_published_batch()

    # C14. Manifest와 실제 레코드 수 불일치
    def test_row_count_mismatch(self):

        self.manifest["files"][0]["row_count"] = 2

        self.write_manifest()

        with self.assertRaisesRegex(
            JobCollectionError,
            "CSV record count",
        ):

            self.collect()

        self.assert_no_published_batch()

    # C15. 잘못된 CSV 구조 거부
    def test_invalid_csv_structure(self):

        self.csv_path.write_text(
            "source,source_id\nwanted,1\n",
            encoding="utf-8",
        )

        self.refresh_csv_manifest()

        with self.assertRaises(ValueError):

            self.collect()

        self.assert_no_published_batch()

    # C16. 문자열 타입의 시뮬레이션 플래그 거부
    def test_invalid_simulation_flag(self):

        self.manifest["simulated_collection"] = "true"

        self.write_manifest()

        with self.assertRaisesRegex(
            JobManifestError,
            "Simulated collection is not supported",
        ):

            self.collect()

        self.assert_no_published_batch()

    # C17. 테스트 데이터와 발표용 데이터 분리
    def test_test_dataset_isolation(self):

        self.dataset_purpose = "test"

        self.manifest["dataset_purpose"] = "test"

        self.write_manifest()

        directory = self.collect()

        self.assertEqual(
            directory,
            self.expected_directory(purpose="test"),
        )

        self.assertFalse(
            (self.output_root / "raw").exists()
        )

        manifest = self.read_output_manifest(
            directory
        )

        records = self.read_output_records(
            directory
        )

        self.assertIs(
            manifest["is_fixture"],
            True,
        )

        self.assertIs(
            records[0]["is_fixture"],
            True,
        )

        self.assertEqual(
            records[0]["dataset_purpose"],
            "test",
        )

        self.assertIs(
            manifest["service_import_approved"],
            False,
        )

    # C18. Batch ID와 유입 시각 불일치
    def test_batch_time_mismatch(self):

        with self.assertRaisesRegex(
            JobCollectionError,
            "Batch ID does not match",
        ):

            self.collect(
                batch_id="20261219T084407Z"
            )

        self.assert_no_published_batch()

    # C19. 다른 실행이 생성한 Lock 보호
    def test_existing_batch_lock(self):

        directory = self.expected_directory()

        directory.parent.mkdir(
            parents=True
        )

        lock = (
            directory.parent
            / f".lock-{self.batch_id}"
        )

        lock.mkdir()

        with self.assertRaisesRegex(
            JobCollectionError,
            "Batch is locked",
        ):

            self.collect()

        self.assertTrue(lock.is_dir())

        self.assertFalse(directory.exists())

        self.assertFalse(
            list(directory.parent.glob(".tmp-*"))
        )

    # C20. JSONL 저장 도중 장애 발생
    def test_write_failure_cleanup(self):

        def fail_after_partial_write(
            path,
            records,
            metadata,
        ):

            path.write_text(
                '{"partial":',
                encoding="utf-8",
            )

            raise OSError(
                "Injected write failure"
            )

        with patch(
            "data.collector.collect_jobs_csv.write_raw_jsonl",
            side_effect=fail_after_partial_write,
        ):

            with self.assertRaisesRegex(
                OSError,
                "Injected write failure",
            ):

                self.collect()

        self.assert_no_published_batch()

        # 장애 이후 동일 배치 재실행 가능 여부
        directory = self.collect()

        self.assertTrue(directory.is_dir())

    # C21. 정상 수집 및 원본 데이터 보존
    def test_successful_collection(self):

        directory = self.collect()

        self.assertEqual(
            directory,
            self.expected_directory(),
        )

        self.assertEqual(
            {
                path.name
                for path in directory.iterdir()
            },
            {
                "jobs.jsonl",
                "collection_manifest.json",
            },
        )

        records = self.read_output_records(
            directory
        )

        manifest = self.read_output_manifest(
            directory
        )

        self.assertEqual(len(records), 1)

        self.assertEqual(records[0]["source"], "wanted")
        self.assertEqual(records[0]["data_origin"], "real")
        self.assertEqual(manifest["data_origin"], "real")

        self.assertIs(
            records[0]["is_simulated_collection"],
            False,
        )

        self.assertIs(
            manifest["is_simulated_collection"],
            False,
        )

        self.assertIs(records[0]["is_fixture"], False)
        self.assertIs(manifest["is_fixture"], False)

        self.assertEqual(
            records[0]["payload"],
            self.payload,
        )

        self.assertEqual(
            records[0]["input_row_number"],
            1,
        )

        self.assertEqual(
            manifest["output"]["row_count"],
            1,
        )

        self.assertEqual(
            manifest["output"]["sha256"],
            self.sha256(directory / "jobs.jsonl"),
        )

        self.assertEqual(
            manifest["status"],
            "complete",
        )

        self.assertIs(
            manifest["service_import_approved"],
            False,
        )

        self.assertFalse(
            list(directory.parent.glob(".lock-*"))
        )

        self.assertFalse(
            list(directory.parent.glob(".tmp-*"))
        )

    # C22. 미지원 Manifest 스키마 버전 거부
    def test_unsupported_manifest_version(self):

        self.manifest["schema_version"] = 2

        self.write_manifest()

        with self.assertRaises(ValueError):

            self.collect()

        self.assert_no_published_batch()

    # C23. 서비스 적재 승인 플래그 보호
    def test_service_import_approval(self):

        self.manifest["service_import_approved"] = True

        self.write_manifest()

        with self.assertRaises(ValueError):

            self.collect()

        self.assert_no_published_batch()

    # C24. Batch ID 또는 유입 시각만 전달한 경우
    def test_partial_batch_time(self):

        for overrides in (
            {"batch_id": None},
            {"ingested_at": None},
        ):

            with self.subTest(overrides=overrides):

                with self.assertRaisesRegex(
                    JobCollectionError,
                    "must be provided together",
                ):

                    self.collect(**overrides)

                self.assert_no_published_batch()

    # C25. UTC/KST 날짜 경계 검증
    def test_kst_date_boundary(self):

        batch_id = "20261219T150000Z"

        directory = self.collect(
            batch_id=batch_id,
            ingested_at="2026-12-19T15:00:00.000Z",
        )

        self.assertEqual(
            directory,
            self.expected_directory(
                collected_date="2026-12-20",
                batch_id=batch_id,
            ),
        )

        manifest = self.read_output_manifest(
            directory
        )

        self.assertEqual(
            manifest["collected_date"],
            "2026-12-20",
        )

    # C26. JSONL 검증 실패 시 최종 배치 미확정
    def test_output_validation_failure(self):

        with patch(
            "data.collector.collect_jobs_csv.verify_raw_jsonl",
            side_effect=JobCollectionError(
                "Injected validation failure"
            ),
        ):

            with self.assertRaisesRegex(
                JobCollectionError,
                "Injected validation failure",
            ):

                self.collect()

        self.assert_no_published_batch()

    # C27. 시뮬레이션 플래그 누락 거부
    def test_missing_simulation_flag(self):

        del self.manifest["simulated_collection"]

        self.write_manifest()

        with self.assertRaisesRegex(
            JobManifestError,
            "Simulated collection is not supported",
        ):

            self.collect()

        self.assert_no_published_batch()

    # C28. 명시적인 false 값 보존
    def test_false_simulation_flag(self):

        self.manifest["simulated_collection"] = False

        self.write_manifest()

        directory = self.collect()

        manifest = self.read_output_manifest(
            directory
        )

        records = self.read_output_records(
            directory
        )

        self.assertIs(
            manifest["is_simulated_collection"],
            False,
        )

        self.assertIs(
            records[0]["is_simulated_collection"],
            False,
        )


    # C29. 합성 데이터 유형 거부
    def test_synthetic_origin_rejected(self):

        self.manifest["data_origin"] = "synthetic"
        self.write_manifest()

        with self.assertRaisesRegex(
            JobManifestError,
            "Unsupported data origin",
        ):
            self.collect()

        self.assert_no_published_batch()

    # C30. 시뮬레이션 수집 거부
    def test_simulated_collection_rejected(self):

        self.manifest["simulated_collection"] = True
        self.write_manifest()

        with self.assertRaisesRegex(
            JobManifestError,
            "Simulated collection is not supported",
        ):
            self.collect()

        self.assert_no_published_batch()

    # C31. 합성 데이터 출처 거부
    def test_synthetic_source_rejected(self):

        self.payload["source"] = "synthetic"
        self.write_csv()
        self.refresh_csv_manifest()

        with self.assertRaisesRegex(
            ValueError,
            "Unsupported job source",
        ):
            self.collect()

        self.assert_no_published_batch()

    # C32. 미지원 출처 거부
    def test_unknown_source_rejected(self):

        self.payload["source"] = "unknown"
        self.write_csv()
        self.refresh_csv_manifest()

        with self.assertRaisesRegex(
            ValueError,
            "Unsupported job source",
        ):
            self.collect()

        self.assert_no_published_batch()


if __name__ == "__main__":
    unittest.main()
