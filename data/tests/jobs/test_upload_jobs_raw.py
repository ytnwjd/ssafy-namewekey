"""Raw Batch Uploader의 통합 및 장애 처리 테스트."""

import hashlib
import json
import tempfile
import unittest

from pathlib import Path
from unittest.mock import patch

from data.common.job_schema import RAW_CSV_COLUMNS

from data.collector.upload_jobs_raw import (
    MANIFEST_FILENAME,
    RAW_FILENAME,
    RawBatchUploadError,
    verify_local_batch,
    upload_raw_batch,
    main,
)

from data.storage.hdfs_batch import HdfsBatchError


# 1. 테스트용 SHA256 계산
def digest(content):

    return hashlib.sha256(content).hexdigest()


# 2. 메모리 기반 Fake HDFS
class FakeHdfs:

    def __init__(self):

        self.directories = {"/"}
        self.files = {}

    def exists(self, path):

        return (
            path in self.directories
            or path in self.files
        )

    def make_directory(self, path):

        current = ""

        for part in path.strip("/").split("/"):

            if not part:

                continue

            current += "/" + part

            if current in self.files:

                raise HdfsBatchError("Path is a file")

            self.directories.add(current)

    def create_file(self, path, content):

        if self.exists(path):

            raise HdfsBatchError("File already exists")

        parent = path.rsplit("/", 1)[0] or "/"

        if parent not in self.directories:

            raise HdfsBatchError("Missing parent")

        self.files[path] = content

    def read_file(self, path):

        if path not in self.files:

            raise HdfsBatchError("File not found")

        return self.files[path]

    def get_file_status(self, path):

        if path in self.files:

            return {
                "type": "FILE",
                "length": len(self.files[path]),
            }

        if path in self.directories:

            return {
                "type": "DIRECTORY",
                "length": 0,
            }

        return None

    def list_status(self, path):

        if path not in self.directories:

            raise HdfsBatchError("Directory not found")

        prefix = path.rstrip("/") + "/"

        result = []

        for item in sorted(
            self.directories | set(self.files)
        ):

            if not item.startswith(prefix):

                continue

            suffix = item[len(prefix):]

            if not suffix or "/" in suffix:

                continue

            result.append({
                "pathSuffix": suffix,
                **self.get_file_status(item),
            })

        return result

    def rename(self, source, destination):

        if source not in self.directories:

            raise HdfsBatchError("Source not found")

        if self.exists(destination):

            raise HdfsBatchError("Destination exists")

        directories = {
            item for item in self.directories
            if item == source
            or item.startswith(source + "/")
        }

        files = {
            item: content
            for item, content in self.files.items()
            if item.startswith(source + "/")
        }

        for item in directories:

            self.directories.remove(item)

            self.directories.add(
                destination + item[len(source):]
            )

        for item, content in files.items():

            del self.files[item]

            self.files[
                destination + item[len(source):]
            ] = content

    def delete(self, path, *, recursive=False):

        if path in self.files:

            del self.files[path]
            return

        if path not in self.directories:

            raise HdfsBatchError("Path not found")

        children = [
            item
            for item in self.directories | set(self.files)
            if item.startswith(path + "/")
        ]

        if children and not recursive:

            raise HdfsBatchError("Directory not empty")

        for item in children:

            self.directories.discard(item)
            self.files.pop(item, None)

        self.directories.remove(path)


class RawBatchUploadTests(unittest.TestCase):

    BATCH_ID = "20261219T084406Z"

    INGESTED_AT = "2026-12-19T08:44:06.399Z"

    # 3. 테스트별 독립 배치 생성
    def setUp(self):

        self.temp = tempfile.TemporaryDirectory()

        self.addCleanup(self.temp.cleanup)

        self.directory = (
            Path(self.temp.name)
            / f"batch_id={self.BATCH_ID}"
        )

        self.directory.mkdir()

        self.raw_path = self.directory / RAW_FILENAME

        self.manifest_path = (
            self.directory / MANIFEST_FILENAME
        )

        self.hdfs = FakeHdfs()

        self.build_batch()

    # 4. 테스트용 Raw Envelope 및 Manifest 생성
    def build_batch(self, purpose="demo"):

        payload = {
            column: ""
            for column in RAW_CSV_COLUMNS
        }

        payload.update({
            "source": "wanted",
            "source_id": "WANTED-TEST-000001",
            "url": "https://example.invalid/job/1",
            "company_name_raw": "테스트 기업",
            "title": "데이터 엔지니어",
            "collected_at": self.INGESTED_AT,
            "raw_text": "자격요건\nPython, Kafka",
        })

        self.record = {
            "schema_version": 1,
            "source": "wanted",
            "source_id": payload["source_id"],
            "data_origin": "real",
            "dataset_purpose": purpose,
            "dataset_version": "wanted_v001",
            "is_fixture": purpose == "test",
            "is_simulated_collection": False,
            "batch_id": self.BATCH_ID,
            "ingested_at": self.INGESTED_AT,
            "source_file": "wanted_jobs_merged_160.csv",
            "input_row_number": 1,
            "payload": payload,
        }

        self.manifest = {
            "schema_version": 1,
            "dataset_version": "wanted_v001",
            "dataset_purpose": purpose,
            "data_origin": "real",
            "is_fixture": purpose == "test",
            "is_simulated_collection": False,
            "batch_id": self.BATCH_ID,
            "ingested_at": self.INGESTED_AT,
            "collected_date": "2026-12-19",
            "reference_timezone": "Asia/Seoul",
            "input": {
            "filename": "wanted_jobs_merged_160.csv",
                "sha256": "a" * 64,
                "manifest_sha256": "b" * 64,
                "row_count": 1,
            },
            "output": {
                "filename": RAW_FILENAME,
                "row_count": 1,
            },
            "status": "complete",
            "service_import_approved": False,
        }

        self.write_raw()

        self.write_manifest()

    def write_raw(self):

        content = (
            json.dumps(
                self.record,
                ensure_ascii=False,
            ) + "\n"
        ).encode("utf-8")

        self.raw_path.write_bytes(content)

        self.manifest["output"].update({
            "sha256": digest(content),
            "size_bytes": len(content),
        })

    def write_manifest(self):

        content = json.dumps(
            self.manifest,
            ensure_ascii=False,
        ).encode("utf-8")

        self.manifest_path.write_bytes(content)

        self.manifest_sha256 = digest(content)

    def verify(self):

        return verify_local_batch(
            self.directory,
            expected_manifest_sha256=self.manifest_sha256,
        )

    def lock_path(self, batch):

        return (
            f"{batch.hdfs_parent}/"
            f".lock-{batch.batch_id}"
        )

    def temporary_paths(self):

        return {
            path
            for path in self.hdfs.directories
            if path.rsplit("/", 1)[-1].startswith(".tmp-")
        }

    def assert_clean_failure(self, batch):

        self.assertFalse(
            self.hdfs.exists(batch.hdfs_destination)
        )

        self.assertFalse(
            self.hdfs.exists(self.lock_path(batch))
        )

        self.assertEqual(
            self.temporary_paths(),
            set(),
        )

    # U01: 정상 로컬 배치
    def test_valid_local_batch(self):

        batch = self.verify()

        self.assertEqual(batch.row_count, 1)

        self.assertEqual(
            batch.raw_bytes,
            self.raw_path.read_bytes(),
        )

        self.assertEqual(
            batch.manifest_bytes,
            self.manifest_path.read_bytes(),
        )

        self.assertEqual(
            batch.raw_sha256,
            digest(batch.raw_bytes),
        )

    # U02: Manifest 해시 불일치
    def test_manifest_hash_mismatch(self):

        with self.assertRaises(RawBatchUploadError):

            verify_local_batch(
                self.directory,
                expected_manifest_sha256="0" * 64,
            )

    # U03: Raw JSONL 변조
    def test_raw_hash_mismatch(self):

        self.raw_path.write_bytes(b"modified\n")

        with self.assertRaises(RawBatchUploadError):

            self.verify()

    # U04: 예상하지 않은 배치 파일
    def test_unexpected_artifact(self):

        (self.directory / "unexpected.txt").touch()

        with self.assertRaises(RawBatchUploadError):

            self.verify()

    # U05: 레코드 수 불일치
    def test_row_count_mismatch(self):

        self.manifest["input"]["row_count"] = 2
        self.manifest["output"]["row_count"] = 2

        self.write_manifest()

        with self.assertRaises(RawBatchUploadError):

            self.verify()

    # U06: 서비스 Import 승인값 오류
    def test_service_import_approval(self):

        self.manifest["service_import_approved"] = True

        self.write_manifest()

        with self.assertRaises(RawBatchUploadError):

            self.verify()

    # U07: Envelope 메타데이터 불일치
    def test_envelope_mismatch(self):

        self.record["dataset_version"] = "other_v001"

        self.write_raw()
        self.write_manifest()

        with self.assertRaises(RawBatchUploadError):

            self.verify()

    # U08: 테스트 데이터 격리
    def test_test_dataset_isolation(self):

        self.build_batch(purpose="test")

        batch = self.verify()

        self.assertTrue(
            batch.hdfs_destination.startswith(
                "/test/raw/jobs/"
            )
        )

        upload_raw_batch(self.hdfs, batch)

        self.assertTrue(
            self.hdfs.exists(batch.hdfs_destination)
        )

        self.assertFalse(
            self.hdfs.exists("/raw/jobs")
        )

    # U09: 정상 HDFS 적재
    def test_successful_upload(self):

        batch = self.verify()

        result = upload_raw_batch(
            self.hdfs,
            batch,
        )

        self.assertEqual(
            result,
            batch.hdfs_destination,
        )

        self.assertEqual(
            self.hdfs.files[
                f"{result}/{RAW_FILENAME}"
            ],
            batch.raw_bytes,
        )

        self.assertEqual(
            self.hdfs.files[
                f"{result}/{MANIFEST_FILENAME}"
            ],
            batch.manifest_bytes,
        )

        self.assertFalse(
            self.hdfs.exists(self.lock_path(batch))
        )

        self.assertEqual(
            self.temporary_paths(),
            set(),
        )

    # U10: 중복 배치 보호
    def test_duplicate_batch(self):

        batch = self.verify()

        upload_raw_batch(self.hdfs, batch)

        previous_files = dict(self.hdfs.files)

        with self.assertRaises(RawBatchUploadError):

            upload_raw_batch(self.hdfs, batch)

        self.assertEqual(
            self.hdfs.files,
            previous_files,
        )

    # U11: 기존 Lock 보호
    def test_existing_lock(self):

        batch = self.verify()

        self.hdfs.make_directory(batch.hdfs_parent)

        lock = self.lock_path(batch)

        self.hdfs.create_file(
            lock,
            b"another-owner",
        )

        with self.assertRaises(HdfsBatchError):

            upload_raw_batch(self.hdfs, batch)

        self.assertEqual(
            self.hdfs.read_file(lock),
            b"another-owner",
        )

        self.assertFalse(
            self.hdfs.exists(batch.hdfs_destination)
        )

        self.assertEqual(
            self.temporary_paths(),
            set(),
        )

    # U12: Raw 파일 전송 실패
    def test_raw_upload_failure(self):

        batch = self.verify()

        original = self.hdfs.create_file

        def fail_raw(path, content):

            if path.endswith("/" + RAW_FILENAME):

                raise HdfsBatchError("Raw upload failed")

            return original(path, content)

        with patch.object(
            self.hdfs,
            "create_file",
            side_effect=fail_raw,
        ):

            with self.assertRaises(HdfsBatchError):

                upload_raw_batch(self.hdfs, batch)

        self.assert_clean_failure(batch)

    # U13: Manifest 전송 실패
    def test_manifest_upload_failure(self):

        batch = self.verify()

        original = self.hdfs.create_file

        def fail_manifest(path, content):

            if path.endswith("/" + MANIFEST_FILENAME):

                raise HdfsBatchError(
                    "Manifest upload failed"
                )

            return original(path, content)

        with patch.object(
            self.hdfs,
            "create_file",
            side_effect=fail_manifest,
        ):

            with self.assertRaises(HdfsBatchError):

                upload_raw_batch(self.hdfs, batch)

        self.assert_clean_failure(batch)

    # U14: Read-back 데이터 손상
    def test_readback_corruption(self):

        batch = self.verify()

        original = self.hdfs.read_file

        def corrupted_read(path):

            content = original(path)

            if path.endswith("/" + RAW_FILENAME):

                return b"X" + content[1:]

            return content

        with patch.object(
            self.hdfs,
            "read_file",
            side_effect=corrupted_read,
        ):

            with self.assertRaises(RawBatchUploadError):

                upload_raw_batch(self.hdfs, batch)

        self.assert_clean_failure(batch)

    # U15: Lock 소유권 변경
    def test_lock_ownership_lost(self):

        batch = self.verify()

        lock = self.lock_path(batch)

        original = self.hdfs.create_file

        def replace_lock(path, content):

            original(path, content)

            if path.endswith("/" + MANIFEST_FILENAME):

                self.hdfs.files[lock] = b"other-owner"

        with patch.object(
            self.hdfs,
            "create_file",
            side_effect=replace_lock,
        ):

            with self.assertRaises(RawBatchUploadError):

                upload_raw_batch(self.hdfs, batch)

        self.assertEqual(
            self.hdfs.files[lock],
            b"other-owner",
        )

        self.assertFalse(
            self.hdfs.exists(batch.hdfs_destination)
        )

        self.assertEqual(
            len(self.temporary_paths()),
            1,
        )

    # U16: RENAME 실패
    def test_rename_failure(self):

        batch = self.verify()

        with patch.object(
            self.hdfs,
            "rename",
            side_effect=HdfsBatchError("Rename failed"),
        ):

            with self.assertRaises(HdfsBatchError):

                upload_raw_batch(self.hdfs, batch)

        self.assertTrue(
            self.hdfs.exists(self.lock_path(batch))
        )

        self.assertFalse(
            self.hdfs.exists(batch.hdfs_destination)
        )

        self.assertEqual(
            len(self.temporary_paths()),
            1,
        )

    # U17: RENAME 성공 후 응답 유실
    def test_rename_response_lost(self):

        batch = self.verify()

        original = self.hdfs.rename

        def lost_response(source, destination):

            original(source, destination)

            raise HdfsBatchError("Response lost")

        with patch.object(
            self.hdfs,
            "rename",
            side_effect=lost_response,
        ):

            with self.assertRaises(HdfsBatchError):

                upload_raw_batch(self.hdfs, batch)

        self.assertTrue(
            self.hdfs.exists(batch.hdfs_destination)
        )

        self.assertTrue(
            self.hdfs.exists(self.lock_path(batch))
        )

        self.assertEqual(
            self.hdfs.files[
                f"{batch.hdfs_destination}/{RAW_FILENAME}"
            ],
            batch.raw_bytes,
        )

        self.assertEqual(
            self.temporary_paths(),
            set(),
        )

    # U18: 최종 배치 검증 실패
    def test_final_verification_failure(self):

        batch = self.verify()

        original = self.hdfs.read_file

        def final_read_failure(path):

            if path.startswith(
                batch.hdfs_destination + "/"
            ):

                raise HdfsBatchError(
                    "Final verification failed"
                )

            return original(path)

        with patch.object(
            self.hdfs,
            "read_file",
            side_effect=final_read_failure,
        ):

            with self.assertRaises(HdfsBatchError):

                upload_raw_batch(self.hdfs, batch)

        self.assertTrue(
            self.hdfs.exists(batch.hdfs_destination)
        )

        self.assertTrue(
            self.hdfs.exists(self.lock_path(batch))
        )

    # U19: Lock 삭제 실패
    def test_lock_cleanup_failure(self):

        batch = self.verify()

        original = self.hdfs.delete

        def fail_lock_delete(path, *, recursive=False):

            if path == self.lock_path(batch):

                raise HdfsBatchError(
                    "Lock cleanup failed"
                )

            return original(
                path,
                recursive=recursive,
            )

        with patch.object(
            self.hdfs,
            "delete",
            side_effect=fail_lock_delete,
        ):

            with self.assertRaises(RawBatchUploadError):

                upload_raw_batch(self.hdfs, batch)

        self.assertTrue(
            self.hdfs.exists(batch.hdfs_destination)
        )

        self.assertTrue(
            self.hdfs.exists(self.lock_path(batch))
        )

    # U20: Dry-run에서 HDFS 연결 금지
    def test_dry_run_no_hdfs_connection(self):

        arguments = [
            "upload_jobs_raw",
            "--batch-dir",
            str(self.directory),
            "--manifest-sha256",
            self.manifest_sha256,
            "--dry-run",
        ]

        with patch(
            "sys.argv",
            arguments,
        ):

            with patch(
                "data.collector.upload_jobs_raw.HdfsBatchClient"
            ) as client_factory:

                self.assertEqual(main(), 0)

                client_factory.assert_not_called()



    # U21: Lock 생성 성공 후 응답 유실
    def test_lock_creation_response_lost(self):

        from contextlib import redirect_stderr
        from io import StringIO

        batch = self.verify()
        lock = self.lock_path(batch)
        original = self.hdfs.create_file
        errors = StringIO()

        def lost_response(path, content):

            original(path, content)

            if path == lock:

                raise HdfsBatchError("Response lost")

        with redirect_stderr(errors):

            with patch.object(
                self.hdfs,
                "create_file",
                side_effect=lost_response,
            ):

                with self.assertRaises(HdfsBatchError):

                    upload_raw_batch(self.hdfs, batch)

        self.assertTrue(self.hdfs.exists(lock))

        self.assertFalse(
            self.hdfs.exists(batch.hdfs_destination)
        )

        self.assertEqual(self.temporary_paths(), set())

        owner = json.loads(
            self.hdfs.read_file(lock)
        )["owner_token"]

        self.assertIn(
            "LOCK_CREATION_UNCONFIRMED",
            errors.getvalue(),
        )

        self.assertIn(lock, errors.getvalue())

        self.assertIn(owner, errors.getvalue())

    # U22: Lock 생성 요청 자체 실패
    def test_lock_creation_request_failed(self):

        batch = self.verify()

        with patch.object(
            self.hdfs,
            "create_file",
            side_effect=HdfsBatchError("Request failed"),
        ):

            with patch.object(
                self.hdfs,
                "delete",
                wraps=self.hdfs.delete,
            ) as delete:

                with self.assertRaises(HdfsBatchError):

                    upload_raw_batch(self.hdfs, batch)

                delete.assert_not_called()

        self.assert_clean_failure(batch)

    # U23: 임시 디렉터리 생성 성공 후 응답 유실
    def test_temporary_creation_response_lost(self):

        from contextlib import redirect_stderr
        from io import StringIO

        batch = self.verify()
        original = self.hdfs.make_directory
        errors = StringIO()

        def lost_response(path):

            original(path)

            if "/.tmp-" in path:

                raise HdfsBatchError("Response lost")

        with redirect_stderr(errors):

            with patch.object(
                self.hdfs,
                "make_directory",
                side_effect=lost_response,
            ):

                with self.assertRaises(HdfsBatchError):

                    upload_raw_batch(self.hdfs, batch)

        self.assertTrue(
            self.hdfs.exists(self.lock_path(batch))
        )

        self.assertEqual(len(self.temporary_paths()), 1)

        self.assertFalse(
            self.hdfs.exists(batch.hdfs_destination)
        )

        self.assertIn(
            "TEMPORARY_CREATION_UNCONFIRMED",
            errors.getvalue(),
        )

        temporary = next(iter(self.temporary_paths()))

        self.assertIn(temporary, errors.getvalue())

    # U24: 임시 디렉터리 생성 전 실패
    def test_temporary_creation_request_failed(self):

        batch = self.verify()
        original = self.hdfs.make_directory

        def fail_before_creation(path):

            if "/.tmp-" in path:

                raise HdfsBatchError("Request failed")

            return original(path)

        with patch.object(
            self.hdfs,
            "make_directory",
            side_effect=fail_before_creation,
        ):

            with self.assertRaises(HdfsBatchError):

                upload_raw_batch(self.hdfs, batch)

        self.assertTrue(
            self.hdfs.exists(self.lock_path(batch))
        )

        self.assertEqual(self.temporary_paths(), set())

        self.assertFalse(
            self.hdfs.exists(batch.hdfs_destination)
        )

    # U25: RENAME 시점 목적지 충돌
    def test_destination_race_preserves_existing_data(self):

        batch = self.verify()
        destination = batch.hdfs_destination
        original = self.hdfs.rename

        def conflicting_rename(source, target):

            self.hdfs.make_directory(target)

            self.hdfs.create_file(
                target + "/protected.jsonl",
                b"existing data",
            )

            return original(source, target)

        with patch.object(
            self.hdfs,
            "rename",
            side_effect=conflicting_rename,
        ):

            with self.assertRaises(HdfsBatchError):

                upload_raw_batch(self.hdfs, batch)

        self.assertEqual(
            self.hdfs.read_file(
                destination + "/protected.jsonl"
            ),
            b"existing data",
        )

        self.assertTrue(
            self.hdfs.exists(self.lock_path(batch))
        )

        self.assertEqual(len(self.temporary_paths()), 1)

    # U26: Lock 삭제 실패 시 성공 로그 금지
    def test_cleanup_failure_no_success_log(self):

        from contextlib import redirect_stdout
        from io import StringIO

        batch = self.verify()
        output = StringIO()
        original = self.hdfs.delete

        def fail_lock_delete(path, *, recursive=False):

            if path == self.lock_path(batch):

                raise HdfsBatchError("Delete failed")

            return original(path, recursive=recursive)

        with redirect_stdout(output):

            with patch.object(
                self.hdfs,
                "delete",
                side_effect=fail_lock_delete,
            ):

                with self.assertRaises(RawBatchUploadError):

                    upload_raw_batch(self.hdfs, batch)

        self.assertNotIn(
            "HDFS_BATCH_FINALIZED:",
            output.getvalue(),
        )

        self.assertTrue(
            self.hdfs.exists(batch.hdfs_destination)
        )

        self.assertTrue(
            self.hdfs.exists(self.lock_path(batch))
        )



if __name__ == "__main__":

    unittest.main()
