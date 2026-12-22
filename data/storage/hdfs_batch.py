"""안전한 배치 적재를 위한 WebHDFS 통신 클라이언트."""

from pathlib import PurePosixPath
from urllib.parse import parse_qs, quote, unquote, urlsplit

import requests


# 1. WebHDFS 전용 예외
class HdfsBatchError(RuntimeError):
    """WebHDFS 요청 또는 응답 검증 실패."""


class HdfsBatchClient:
    """WebHDFS 파일시스템 연산을 제공한다."""

    # 2. 클라이언트 초기화
    def __init__(
        self,
        base_url="http://namenode:9870",
        user="hadoop",
        timeout=(10, 60),
        replication=1,
        session=None,
        allowed_datanodes=(("datanode", 9864),),
    ):

        parsed = urlsplit(base_url)

        if (
            parsed.scheme not in {"http", "https"}
            or not parsed.hostname
            or parsed.username
            or parsed.password
            or parsed.query
            or parsed.fragment
            or parsed.path not in {"", "/"}
        ):

            raise ValueError("Invalid WebHDFS base URL")

        if not isinstance(user, str) or not user.strip():

            raise ValueError("Invalid HDFS user")

        if type(replication) is not int or replication < 1:

            raise ValueError("Invalid replication factor")

        self.base_url = (
            base_url.rstrip("/") + "/webhdfs/v1"
        )

        self.user = user
        self.timeout = timeout
        self.replication = replication
        self._namenode_scheme = parsed.scheme

        try:

            endpoints = tuple(allowed_datanodes)

        except TypeError as error:

            raise ValueError(
                "Invalid DataNode allowlist"
            ) from error

        if not endpoints:

            raise ValueError(
                "DataNode allowlist must not be empty"
            )

        validated_endpoints = set()

        for endpoint in endpoints:

            if (
                not isinstance(endpoint, (tuple, list))
                or len(endpoint) != 2
            ):

                raise ValueError(
                    "Invalid DataNode endpoint"
                )

            host, port = endpoint

            if (
                not isinstance(host, str)
                or not host
                or host != host.strip()
                or any(
                    character.isspace()
                    or character in "/\\@?#"
                    for character in host
                )
                or type(port) is not int
                or not 1 <= port <= 65535
            ):

                raise ValueError(
                    "Invalid DataNode host or port"
                )

            validated_endpoints.add(
                (host.lower(), port)
            )

        self.allowed_datanodes = frozenset(
            validated_endpoints
        )

        self.session = (
            session
            if session is not None
            else requests.Session()
        )

        self._owns_session = session is None

    # 3. 세션 자원 관리
    def close(self):

        if self._owns_session:

            self.session.close()

    def __enter__(self):

        return self

    def __exit__(
        self,
        exc_type,
        exc_value,
        traceback,
    ):

        self.close()

    # 4. HDFS 절대 경로 검증
    @staticmethod
    def validate_path(path):

        if not isinstance(path, str):

            raise ValueError("HDFS path must be a string")

        if not path.startswith("/"):

            raise ValueError("HDFS path must be absolute")

        if (
            "\\" in path
            or "\x00" in path
            or "//" in path
        ):

            raise ValueError("Invalid HDFS path")

        if any(
            part in {".", ".."}
            for part in path.split("/")
        ):

            raise ValueError("Invalid HDFS path segment")

        if path != "/" and path.endswith("/"):

            raise ValueError("Trailing slash is not allowed")

        return path

    # 5. WebHDFS URL 생성
    def _url(self, path):

        path = self.validate_path(path)

        return self.base_url + quote(
            path,
            safe="/",
        )

    # 6. HTTP 요청 공통 처리
    def _request(
        self,
        method,
        url,
        *,
        expected_status,
        params=None,
        data=None,
        allow_not_found=False,
    ):

        try:

            response = self.session.request(
                method=method,
                url=url,
                params=params,
                data=data,
                timeout=self.timeout,
                allow_redirects=False,
            )

        except requests.RequestException as error:

            raise HdfsBatchError(
                f"WebHDFS request failed: {method}"
            ) from error

        if (
            allow_not_found
            and response.status_code == 404
        ):

            return response

        if response.status_code != expected_status:

            status = response.status_code

            response.close()

            raise HdfsBatchError(
                f"Unexpected HTTP status: "
                f"{status}, expected {expected_status}"
            )

        return response

    # 7. NameNode 요청
    def _namenode_request(
        self,
        method,
        path,
        operation,
        *,
        expected_status=200,
        allow_not_found=False,
        **options,
    ):

        params = {
            "op": operation,
            "user.name": self.user,
        }

        params.update(options)

        return self._request(
            method,
            self._url(path),
            expected_status=expected_status,
            params=params,
            allow_not_found=allow_not_found,
        )

    # 8. JSON 응답 검증
    @staticmethod
    def _read_json(response):

        try:

            result = response.json()

        except ValueError as error:

            raise HdfsBatchError(
                "Invalid WebHDFS JSON response"
            ) from error

        finally:

            response.close()

        if not isinstance(result, dict):

            raise HdfsBatchError(
                "Invalid WebHDFS response structure"
            )

        return result

    @classmethod
    def _require_success(cls, response):

        result = cls._read_json(response)

        if result.get("boolean") is not True:

            raise HdfsBatchError(
                "WebHDFS operation returned false"
            )

    # 9. DataNode Redirect 검증
    def _redirect_location(
        self,
        response,
        *,
        path,
        operation,
    ):

        location = response.headers.get("Location")

        response.close()

        if (
            not isinstance(location, str)
            or not location
            or any(
                character.isspace()
                or ord(character) < 32
                or ord(character) == 127
                for character in location
            )
            or "\\" in location
        ):

            raise HdfsBatchError(
                "Missing or invalid DataNode redirect location"
            )

        try:

            parsed = urlsplit(location)

            port = parsed.port

        except ValueError as error:

            raise HdfsBatchError(
                "Invalid DataNode redirect URL"
            ) from error

        if (
            parsed.scheme not in {"http", "https"}
            or not parsed.hostname
            or parsed.username is not None
            or parsed.password is not None
            or parsed.fragment
        ):

            raise HdfsBatchError(
                "Invalid DataNode redirect location"
            )

        if (
            self._namenode_scheme == "https"
            and parsed.scheme != "https"
        ):

            raise HdfsBatchError(
                "HTTPS redirect downgrade is not allowed"
            )

        if port is None:

            port = (
                443
                if parsed.scheme == "https"
                else 80
            )

        endpoint = (
            parsed.hostname.lower(),
            port,
        )

        if endpoint not in self.allowed_datanodes:

            raise HdfsBatchError(
                "DataNode endpoint is not allowed"
            )

        expected_path = (
            "/webhdfs/v1"
            + self.validate_path(path)
        )

        try:

            redirect_path = unquote(
                parsed.path,
                errors="strict",
            )

            query = parse_qs(
                parsed.query,
                keep_blank_values=True,
                strict_parsing=True,
            )

        except (ValueError, UnicodeError) as error:

            raise HdfsBatchError(
                "Invalid DataNode redirect parameters"
            ) from error

        if redirect_path != expected_path:

            raise HdfsBatchError(
                "DataNode redirect path mismatch"
            )

        if query.get("op") != [operation]:

            raise HdfsBatchError(
                "DataNode redirect operation mismatch"
            )

        # CREATE 요청에서 덮어쓰기가 활성화되지 않도록 보호
        if operation == "CREATE":

            if (
                "overwrite" in query
                and query["overwrite"] != ["false"]
            ):

                raise HdfsBatchError(
                    "DataNode redirect overwrite is not allowed"
                )

        return location

    # 10. 파일 또는 디렉터리 상태 조회
    def get_file_status(self, path):

        response = self._namenode_request(
            "GET",
            path,
            "GETFILESTATUS",
            allow_not_found=True,
        )

        if response.status_code == 404:

            result = self._read_json(response)

            remote_exception = result.get(
                "RemoteException"
            )

            if (
                not isinstance(remote_exception, dict)
                or remote_exception.get("exception")
                != "FileNotFoundException"
                or remote_exception.get("javaClassName")
                != "java.io.FileNotFoundException"
            ):

                raise HdfsBatchError(
                    "Unexpected WebHDFS 404 response"
                )

            return None

        result = self._read_json(response)

        status = result.get("FileStatus")

        if not isinstance(status, dict):

            raise HdfsBatchError(
                "Missing FileStatus"
            )

        if status.get("type") not in {
            "FILE",
            "DIRECTORY",
            "SYMLINK",
        }:

            raise HdfsBatchError(
                "Invalid FileStatus type"
            )

        return status

    def exists(self, path):

        return self.get_file_status(path) is not None

    # 11. 디렉터리 내용 조회
    def list_status(self, path):

        response = self._namenode_request(
            "GET",
            path,
            "LISTSTATUS",
        )

        result = self._read_json(response)

        statuses = result.get("FileStatuses")

        if not isinstance(statuses, dict):

            raise HdfsBatchError(
                "Missing FileStatuses"
            )

        files = statuses.get("FileStatus")

        if not isinstance(files, list):

            raise HdfsBatchError(
                "Invalid FileStatus list"
            )

        if not all(
            isinstance(item, dict)
            for item in files
        ):

            raise HdfsBatchError(
                "Invalid FileStatus entry"
            )

        return files

    # 12. 디렉터리 생성
    def make_directory(self, path):

        response = self._namenode_request(
            "PUT",
            path,
            "MKDIRS",
        )

        self._require_success(response)

    # 13. 덮어쓰기 없는 파일 생성
    def create_file(self, path, content):

        self.validate_path(path)

        if path == "/":

            raise ValueError(
                "Cannot create file at root"
            )

        if not isinstance(content, bytes):

            raise TypeError(
                "File content must be bytes"
            )

        response = self._namenode_request(
            "PUT",
            path,
            "CREATE",
            expected_status=307,
            overwrite="false",
            replication=str(self.replication),
        )

        location = self._redirect_location(
            response,
            path=path,
            operation="CREATE",
        )

        response = self._request(
            "PUT",
            location,
            expected_status=201,
            data=content,
        )

        response.close()

    # 14. 파일 다운로드
    def read_file(self, path):

        response = self._namenode_request(
            "GET",
            path,
            "OPEN",
            expected_status=307,
        )

        location = self._redirect_location(
            response,
            path=path,
            operation="OPEN",
        )

        response = self._request(
            "GET",
            location,
            expected_status=200,
        )

        try:

            return response.content

        finally:

            response.close()

    # 15. 경로 이동
    def rename(self, source, destination):

        self.validate_path(source)
        self.validate_path(destination)

        if source == "/" or destination == "/":

            raise ValueError(
                "Cannot rename root directory"
            )

        if source == destination:

            raise ValueError(
                "Source and destination are identical"
            )

        if PurePosixPath(source) in (
            PurePosixPath(destination).parents
        ):

            raise ValueError(
                "Destination is inside source"
            )

        if self.exists(destination):

            raise HdfsBatchError(
                "Rename destination already exists"
            )

        response = self._namenode_request(
            "PUT",
            source,
            "RENAME",
            destination=destination,
        )

        self._require_success(response)

    # 16. 파일 또는 디렉터리 삭제
    def delete(self, path, *, recursive=False):

        self.validate_path(path)

        if path == "/":

            raise ValueError(
                "Cannot delete root directory"
            )

        if type(recursive) is not bool:

            raise TypeError(
                "recursive must be boolean"
            )

        response = self._namenode_request(
            "DELETE",
            path,
            "DELETE",
            recursive=str(recursive).lower(),
        )

        self._require_success(response)
