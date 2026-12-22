"""Mock 기반 WebHDFS Client 단위 테스트."""

import unittest

from unittest.mock import Mock, patch

import requests

from data.storage.hdfs_batch import (
    HdfsBatchClient,
    HdfsBatchError,
)


# 1. 가상 HTTP 응답 생성
def make_response(
    status=200,
    payload=None,
    headers=None,
    content=b"",
):

    response = Mock(spec=requests.Response)

    response.status_code = status
    response.headers = headers or {}
    response.content = content
    response.json.return_value = payload

    return response


class HdfsBatchClientTests(unittest.TestCase):

    BASE_URL = "http://namenode:9870/webhdfs/v1"

    REDIRECT_URL = (
        "http://datanode:9864/webhdfs/v1/raw/jobs.jsonl"
        "?op=CREATE"
    )

    # 2. 테스트별 독립 Mock Session 생성
    def setUp(self):

        self.session = Mock(spec=requests.Session)

        self.client = HdfsBatchClient(
            session=self.session,
        )

    def tearDown(self):

        self.client.close()

    # W01: 기본 설정
    def test_default_configuration(self):

        self.assertEqual(
            self.client.base_url,
            self.BASE_URL,
        )

        self.assertEqual(self.client.user, "hadoop")
        self.assertEqual(self.client.replication, 1)
        self.assertEqual(self.client.timeout, (10, 60))

    # W02: 잘못된 Base URL
    def test_invalid_base_urls(self):

        urls = [
            "",
            "ftp://namenode",
            "http://",
            "http://user:password@namenode",
            "http://namenode/path",
            "http://namenode?key=value",
            "http://namenode#fragment",
        ]

        for url in urls:

            with self.subTest(url=url):

                with self.assertRaises(ValueError):

                    HdfsBatchClient(base_url=url)

    # W03: 잘못된 초기화 인자
    def test_invalid_configuration(self):

        options = [
            {"user": ""},
            {"user": " "},
            {"user": None},
            {"replication": 0},
            {"replication": -1},
            {"replication": True},
            {"replication": "1"},
        ]

        for option in options:

            with self.subTest(option=option):

                with self.assertRaises(ValueError):

                    HdfsBatchClient(**option)

    # W04: 정상 경로 및 URL Encoding
    def test_valid_paths_and_encoding(self):

        paths = [
            "/",
            "/raw/jobs",
            "/test/raw/jobs",
            "/raw/jobs/source=synthetic",
            "/raw/jobs/한글",
        ]

        for path in paths:

            with self.subTest(path=path):

                self.assertEqual(
                    self.client.validate_path(path),
                    path,
                )

        self.assertEqual(
            self.client._url("/raw/jobs/한글"),
            self.BASE_URL + "/raw/jobs/%ED%95%9C%EA%B8%80",
        )

    # W05: 비정상 경로
    def test_invalid_paths(self):

        paths = [
            None,
            "",
            "raw/jobs",
            "/raw/../jobs",
            "/raw/./jobs",
            "/raw//jobs",
            "/raw/jobs/",
            "/raw\\jobs",
            "/raw/\x00jobs",
            "C:/raw/jobs",
        ]

        for path in paths:

            with self.subTest(path=path):

                with self.assertRaises(ValueError):

                    self.client.validate_path(path)

        self.session.request.assert_not_called()

    # W06: GETFILESTATUS 정상 응답
    def test_get_file_status(self):

        status = {
            "type": "FILE",
            "length": 123,
        }

        response = make_response(
            payload={"FileStatus": status},
        )

        self.session.request.return_value = response

        result = self.client.get_file_status(
            "/raw/jobs.jsonl",
        )

        self.assertEqual(result, status)

        self.session.request.assert_called_once_with(
            method="GET",
            url=self.BASE_URL + "/raw/jobs.jsonl",
            params={
                "op": "GETFILESTATUS",
                "user.name": "hadoop",
            },
            data=None,
            timeout=(10, 60),
            allow_redirects=False,
        )

        response.close.assert_called_once()

    # W07: 경로 없음
    def test_get_file_status_not_found(self):

        response = make_response(
                status=404,
                payload={
                    "RemoteException": {
                        "exception": "FileNotFoundException",
                        "javaClassName": "java.io.FileNotFoundException",
                        "message": "File does not exist",
                    },
                },
            )

        self.session.request.return_value = response

        self.assertIsNone(
            self.client.get_file_status("/missing"),
        )

        response.close.assert_called_once()

    # W08: 권한 오류
    def test_permission_error(self):

        for status in [401, 403]:

            with self.subTest(status=status):

                response = make_response(status=status)

                self.session.request.return_value = response

                with self.assertRaises(HdfsBatchError):

                    self.client.get_file_status("/raw")

                response.close.assert_called_once()

    # W09: LISTSTATUS 정상 응답
    def test_list_status(self):

        entries = [
            {
                "pathSuffix": "jobs.jsonl",
                "type": "FILE",
            },
            {
                "pathSuffix": "collection_manifest.json",
                "type": "FILE",
            },
        ]

        self.session.request.return_value = make_response(
            payload={
                "FileStatuses": {
                    "FileStatus": entries,
                },
            },
        )

        self.assertEqual(
            self.client.list_status("/raw/jobs"),
            entries,
        )

        params = (
            self.session.request.call_args.kwargs["params"]
        )

        self.assertEqual(params["op"], "LISTSTATUS")

    # W10: LISTSTATUS 응답 구조 오류
    def test_invalid_list_status(self):

        payloads = [
            {},
            {"FileStatuses": None},
            {"FileStatuses": {}},
            {"FileStatuses": {"FileStatus": {}}},
            {"FileStatuses": {"FileStatus": [123]}},
        ]

        for payload in payloads:

            with self.subTest(payload=payload):

                self.session.request.return_value = (
                    make_response(payload=payload)
                )

                with self.assertRaises(HdfsBatchError):

                    self.client.list_status("/raw")

    # W11: MKDIRS 정상 응답
    def test_make_directory(self):

        self.session.request.return_value = make_response(
            payload={"boolean": True},
        )

        self.client.make_directory("/raw/jobs")

        self.session.request.assert_called_once_with(
            method="PUT",
            url=self.BASE_URL + "/raw/jobs",
            params={
                "op": "MKDIRS",
                "user.name": "hadoop",
            },
            data=None,
            timeout=(10, 60),
            allow_redirects=False,
        )

    # W12: HTTP 200이지만 작업 실패
    def test_boolean_false(self):

        for payload in [
            {"boolean": False},
            {"boolean": 1},
            {},
        ]:

            with self.subTest(payload=payload):

                self.session.request.return_value = (
                    make_response(payload=payload)
                )

                with self.assertRaises(HdfsBatchError):

                    self.client.make_directory("/raw")

    # W13: JSON 파싱 실패
    def test_invalid_json(self):

        response = make_response()

        response.json.side_effect = ValueError(
            "Invalid JSON",
        )

        self.session.request.return_value = response

        with self.assertRaises(HdfsBatchError):

            self.client.make_directory("/raw")

        response.close.assert_called_once()

    # W14: CREATE의 2단계 파일 전송
    def test_create_file(self):

        redirect = make_response(
            status=307,
            headers={"Location": self.REDIRECT_URL},
        )

        created = make_response(status=201)

        self.session.request.side_effect = [
            redirect,
            created,
        ]

        content = "파이썬\r\nKafka\n".encode("utf-8")

        self.client.create_file(
            "/raw/jobs.jsonl",
            content,
        )

        calls = self.session.request.call_args_list

        self.assertEqual(len(calls), 2)

        self.assertEqual(
            calls[0].kwargs["method"],
            "PUT",
        )

        self.assertIsNone(calls[0].kwargs["data"])

        self.assertEqual(
            calls[1].kwargs["url"],
            self.REDIRECT_URL,
        )

        self.assertEqual(
            calls[1].kwargs["data"],
            content,
        )

        self.assertFalse(
            calls[1].kwargs["allow_redirects"],
        )

        redirect.close.assert_called_once()
        created.close.assert_called_once()

    # W15: 파일 덮어쓰기 금지
    def test_create_file_no_overwrite(self):

        self.session.request.side_effect = [
            make_response(
                status=307,
                headers={"Location": self.REDIRECT_URL},
            ),
            make_response(status=201),
        ]

        self.client.create_file(
            "/raw/jobs.jsonl",
            b"data",
        )

        params = (
            self.session.request.call_args_list[0]
            .kwargs["params"]
        )

        self.assertEqual(params["op"], "CREATE")
        self.assertEqual(params["overwrite"], "false")
        self.assertEqual(params["replication"], "1")

    # W16: 기존 파일 충돌
    def test_create_file_conflict(self):

        self.session.request.side_effect = [
            make_response(
                status=307,
                headers={"Location": self.REDIRECT_URL},
            ),
            make_response(status=403),
        ]

        with self.assertRaises(HdfsBatchError):

            self.client.create_file(
                "/raw/jobs.jsonl",
                b"new content",
            )

        self.assertEqual(
            self.session.request.call_count,
            2,
        )

    # W17: Redirect Location 누락
    def test_missing_redirect_location(self):

        self.session.request.return_value = make_response(
            status=307,
        )

        with self.assertRaises(HdfsBatchError):

            self.client.create_file(
                "/raw/jobs.jsonl",
                b"data",
            )

        self.assertEqual(
            self.session.request.call_count,
            1,
        )

    # W18: 비정상 Redirect URL
    def test_invalid_redirect_location(self):

        locations = [
            "ftp://datanode/file",
            "/relative/path",
            "http://",
            "http://user:password@datanode/file",
            "http://datanode/file#fragment",
        ]

        for location in locations:

            with self.subTest(location=location):

                self.session.request.reset_mock()

                self.session.request.return_value = (
                    make_response(
                        status=307,
                        headers={"Location": location},
                    )
                )

                with self.assertRaises(HdfsBatchError):

                    self.client.read_file("/raw/jobs.jsonl")

                self.assertEqual(
                    self.session.request.call_count,
                    1,
                )

    # W19: OPEN 파일 다운로드
    def test_read_file(self):

        content = b"\xef\xbb\xbfdata\r\n"

        location = (
            "http://datanode:9864/webhdfs/v1/raw/jobs.jsonl"
            "?op=OPEN"
        )

        self.session.request.side_effect = [
            make_response(
                status=307,
                headers={"Location": location},
            ),
            make_response(
                status=200,
                content=content,
            ),
        ]

        self.assertEqual(
            self.client.read_file("/raw/jobs.jsonl"),
            content,
        )

        calls = self.session.request.call_args_list

        self.assertEqual(
            calls[0].kwargs["params"]["op"],
            "OPEN",
        )

        self.assertEqual(
            calls[1].kwargs["url"],
            location,
        )

        self.assertEqual(
            calls[1].kwargs["method"],
            "GET",
        )

    # W20: DataNode 오류
    def test_datanode_error(self):

        self.session.request.side_effect = [
            make_response(
                status=307,
                headers={"Location": self.REDIRECT_URL},
            ),
            make_response(status=500),
        ]

        with self.assertRaises(HdfsBatchError):

            self.client.create_file(
                "/raw/jobs.jsonl",
                b"data",
            )

    # W21: RENAME 정상 처리
    def test_rename(self):

        self.session.request.side_effect = [
            make_response(
                status=404,
                payload={
                    "RemoteException": {
                        "exception": "FileNotFoundException",
                        "javaClassName": "java.io.FileNotFoundException",
                        "message": "File does not exist",
                    },
                },
            ),
            make_response(payload={"boolean": True}),
        ]

        self.client.rename(
            "/raw/.temporary",
            "/raw/batch_id=example",
        )

        calls = self.session.request.call_args_list

        self.assertEqual(len(calls), 2)

        self.assertEqual(
            calls[0].kwargs["params"]["op"],
            "GETFILESTATUS",
        )

        self.assertEqual(
            calls[1].kwargs["params"],
            {
                "op": "RENAME",
                "user.name": "hadoop",
                "destination": "/raw/batch_id=example",
            },
        )

    # W22: 기존 목적지 보호
    def test_rename_existing_destination(self):

        self.session.request.return_value = make_response(
            payload={
                "FileStatus": {
                    "type": "DIRECTORY",
                },
            },
        )

        with self.assertRaises(HdfsBatchError):

            self.client.rename(
                "/raw/.temporary",
                "/raw/existing",
            )

        self.assertEqual(
            self.session.request.call_count,
            1,
        )

    # W23: 잘못된 RENAME 경로
    def test_rename_invalid_paths(self):

        cases = [
            ("/", "/raw"),
            ("/raw", "/"),
            ("/raw", "/raw"),
            ("/raw", "/raw/child"),
        ]

        for source, destination in cases:

            with self.subTest(
                source=source,
                destination=destination,
            ):

                with self.assertRaises(ValueError):

                    self.client.rename(
                        source,
                        destination,
                    )

        self.session.request.assert_not_called()

    # W24: DELETE 정상 처리
    def test_delete(self):

        self.session.request.return_value = make_response(
            payload={"boolean": True},
        )

        self.client.delete(
            "/raw/.temporary",
            recursive=True,
        )

        self.session.request.assert_called_once_with(
            method="DELETE",
            url=self.BASE_URL + "/raw/.temporary",
            params={
                "op": "DELETE",
                "user.name": "hadoop",
                "recursive": "true",
            },
            data=None,
            timeout=(10, 60),
            allow_redirects=False,
        )

    # W25: Root 삭제 및 잘못된 recursive 인자 방지
    def test_delete_root_protection(self):

        with self.assertRaises(ValueError):

            self.client.delete("/", recursive=True)

        with self.assertRaises(TypeError):

            self.client.delete("/raw", recursive="true")

        self.session.request.assert_not_called()

    # W26: DELETE 실패
    def test_delete_failure(self):

        self.session.request.return_value = make_response(
            payload={"boolean": False},
        )

        with self.assertRaises(HdfsBatchError):

            self.client.delete("/raw/.temporary")

    # W27: Connection Error
    def test_connection_error(self):

        self.session.request.side_effect = (
            requests.ConnectionError("Connection refused")
        )

        with self.assertRaises(HdfsBatchError) as result:

            self.client.get_file_status("/raw")

        self.assertIsInstance(
            result.exception.__cause__,
            requests.ConnectionError,
        )

    # W28: Timeout
    def test_timeout(self):

        self.session.request.side_effect = (
            requests.Timeout("Request timeout")
        )

        with self.assertRaises(HdfsBatchError) as result:

            self.client.read_file("/raw/jobs.jsonl")

        self.assertIsInstance(
            result.exception.__cause__,
            requests.Timeout,
        )

    # W29: FileStatus 구조 오류
    def test_invalid_file_status(self):

        payloads = [
            {},
            {"FileStatus": None},
            {"FileStatus": []},
            {"FileStatus": {}},
            {"FileStatus": {"type": "UNKNOWN"}},
        ]

        for payload in payloads:

            with self.subTest(payload=payload):

                self.session.request.return_value = (
                    make_response(payload=payload)
                )

                with self.assertRaises(HdfsBatchError):

                    self.client.get_file_status("/raw")

    # W30: Session 소유권 및 자원 해제
    def test_session_lifecycle(self):

        with HdfsBatchClient(
            session=self.session,
        ):

            pass

        self.session.close.assert_not_called()

        with patch(
            "data.storage.hdfs_batch.requests.Session",
        ) as session_factory:

            owned_session = session_factory.return_value

            with HdfsBatchClient():

                pass

            owned_session.close.assert_called_once()



    # W31~W35: 잘못된 Redirect 목적지 차단
    def assert_redirect_rejected(self, location):

        response = make_response(
            status=307,
            headers={"Location": location},
        )

        self.session.request.return_value = response

        with self.assertRaises(HdfsBatchError):

            self.client.create_file(
                "/raw/jobs.jsonl",
                b"protected data",
            )

        self.session.request.assert_called_once()

        response.close.assert_called_once()

    # W31: 허용되지 않은 호스트
    def test_redirect_untrusted_host(self):

        self.assert_redirect_rejected(
            "http://untrusted:9864/webhdfs/v1/raw/jobs.jsonl"
            "?op=CREATE"
        )

    # W32: 허용되지 않은 포트
    def test_redirect_untrusted_port(self):

        self.assert_redirect_rejected(
            "http://datanode:9999/webhdfs/v1/raw/jobs.jsonl"
            "?op=CREATE"
        )

    # W33: 요청 경로 불일치
    def test_redirect_path_mismatch(self):

        self.assert_redirect_rejected(
            "http://datanode:9864/webhdfs/v1/raw/other.jsonl"
            "?op=CREATE"
        )

    # W34: Operation 불일치
    def test_redirect_operation_mismatch(self):

        self.assert_redirect_rejected(
            "http://datanode:9864/webhdfs/v1/raw/jobs.jsonl"
            "?op=OPEN"
        )

    # W35: 중복 Operation
    def test_redirect_duplicate_operation(self):

        self.assert_redirect_rejected(
            "http://datanode:9864/webhdfs/v1/raw/jobs.jsonl"
            "?op=CREATE&op=OPEN"
        )

    # W36: HTTPS 다운그레이드
    def test_redirect_https_downgrade(self):

        self.client = HdfsBatchClient(
            base_url="https://namenode:9871",
            session=self.session,
        )

        self.assert_redirect_rejected(
            self.REDIRECT_URL
        )

    # W37: RemoteException 누락
    def test_404_without_remote_exception(self):

        response = make_response(
            status=404,
            payload={},
        )

        self.session.request.return_value = response

        with self.assertRaises(HdfsBatchError):

            self.client.exists("/raw/missing")

        response.close.assert_called_once()

    # W38: 잘못된 RemoteException 유형
    def test_404_wrong_exception(self):

        self.session.request.return_value = make_response(
            status=404,
            payload={
                "RemoteException": {
                    "exception": "AccessControlException",
                    "javaClassName":
                        "org.apache.hadoop.security.AccessControlException",
                },
            },
        )

        with self.assertRaises(HdfsBatchError):

            self.client.exists("/raw/protected")

    # W39: 비정상 JSON 404
    def test_404_invalid_json(self):

        response = make_response(status=404)

        response.json.side_effect = ValueError(
            "Invalid JSON"
        )

        self.session.request.return_value = response

        with self.assertRaises(HdfsBatchError):

            self.client.get_file_status("/raw/missing")

        response.close.assert_called_once()

    # W40: 사용자 지정 Allowlist 정상 처리
    def test_custom_datanode_allowlist(self):

        client = HdfsBatchClient(
            session=self.session,
            allowed_datanodes=(
                ("worker-01", 19864),
            ),
        )

        location = (
            "http://worker-01:19864/webhdfs/v1/raw/jobs.jsonl"
            "?op=CREATE&overwrite=false"
        )

        self.session.request.side_effect = [
            make_response(
                status=307,
                headers={"Location": location},
            ),
            make_response(status=201),
        ]

        client.create_file(
            "/raw/jobs.jsonl",
            b"data",
        )

        self.assertEqual(
            self.session.request.call_count,
            2,
        )

        self.assertEqual(
            self.session.request.call_args.kwargs["url"],
            location,
        )

    # W41: Redirect에서 덮어쓰기 활성화 금지
    def test_redirect_overwrite_true(self):

        self.assert_redirect_rejected(
            self.REDIRECT_URL + "&overwrite=true"
        )

    # W42: 잘못된 Allowlist 설정
    def test_invalid_datanode_allowlist(self):

        cases = [
            None,
            (),
            (("datanode", 0),),
            (("datanode", 65536),),
            (("datanode", True),),
            (("datanode", "9864"),),
            (("", 9864),),
            (("user@datanode", 9864),),
            (("data node", 9864),),
            ("datanode",),
        ]

        for value in cases:

            with self.subTest(value=value):

                with self.assertRaises(ValueError):

                    HdfsBatchClient(
                        session=self.session,
                        allowed_datanodes=value,
                    )

        self.session.request.assert_not_called()

    # W43: URL Encoding된 한글 경로
    def test_redirect_encoded_korean_path(self):

        location = (
            "http://datanode:9864/webhdfs/v1/raw/"
            "%ED%95%9C%EA%B8%80"
            "?op=OPEN"
        )

        self.session.request.side_effect = [
            make_response(
                status=307,
                headers={"Location": location},
            ),
            make_response(
                status=200,
                content=b"verified",
            ),
        ]

        self.assertEqual(
            self.client.read_file("/raw/한글"),
            b"verified",
        )

    # W44: 잘못된 Java 예외 클래스
    def test_404_wrong_java_class(self):

        self.session.request.return_value = make_response(
            status=404,
            payload={
                "RemoteException": {
                    "exception": "FileNotFoundException",
                    "javaClassName": "unexpected.Exception",
                },
            },
        )

        with self.assertRaises(HdfsBatchError):

            self.client.exists("/raw/missing")



if __name__ == "__main__":

    unittest.main()
