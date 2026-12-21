import os

import requests


WEBHDFS_URL = os.environ.get(
    "WEBHDFS_URL",
    "http://namenode:9870",
).rstrip("/")

HDFS_USER = os.environ.get(
    "HDFS_USER",
    "hadoop",
)


def make_directory(path):
    """HDFS 디렉터리를 생성한다."""

    response = requests.put(
        f"{WEBHDFS_URL}/webhdfs/v1{path}",
        params={
            "op": "MKDIRS",
            "user.name": HDFS_USER,
        },
        timeout=30,
    )

    response.raise_for_status()

    if not response.json().get("boolean"):
        raise RuntimeError(
            f"HDFS directory creation failed: {path}"
        )


def write_file(path, content):
    """WebHDFS를 이용하여 파일을 저장한다."""

    parent_path = path.rsplit("/", 1)[0]

    make_directory(parent_path)

    # 1. NameNode에 파일 생성 요청
    response = requests.put(
        f"{WEBHDFS_URL}/webhdfs/v1{path}",
        params={
            "op": "CREATE",
            "user.name": HDFS_USER,
            "overwrite": "true",
            "replication": 1,
        },
        allow_redirects=False,
        timeout=30,
    )

    if response.status_code != 307:
        raise RuntimeError(
            f"HDFS CREATE failed: {response.status_code}"
        )

    # 2. NameNode가 알려준 DataNode로 데이터 전송
    datanode_url = response.headers["Location"]

    response = requests.put(
        datanode_url,
        data=content.encode("utf-8"),
        headers={
            "Content-Type": "application/octet-stream",
        },
        timeout=60,
    )

    if response.status_code != 201:
        raise RuntimeError(
            f"HDFS write failed: {response.status_code}"
        )

    return path


def read_file(path):
    """WebHDFS로 파일을 UTF-8 문자열로 읽는다. 파일이 없으면 None."""

    # NameNode가 DataNode 주소로 307 리다이렉트하고, GET은 requests가 따라간다
    response = requests.get(
        f"{WEBHDFS_URL}/webhdfs/v1{path}",
        params={
            "op": "OPEN",
            "user.name": HDFS_USER,
        },
        timeout=60,
    )

    if response.status_code == 404:
        return None

    if response.status_code != 200:
        raise RuntimeError(
            f"HDFS read failed: {response.status_code}"
        )

    return response.content.decode("utf-8")


def rename_file(source, destination):
    """HDFS에서 파일 이름을 바꾼다 (NameNode 메타데이터만 바뀌어 한 번에 바뀐다).

    destination이 이미 있으면 HDFS가 바꾸지 않으므로 False를 돌려준다.
    """

    response = requests.put(
        f"{WEBHDFS_URL}/webhdfs/v1{source}",
        params={
            "op": "RENAME",
            "destination": destination,
            "user.name": HDFS_USER,
        },
        timeout=30,
    )

    if response.status_code != 200:
        raise RuntimeError(
            f"HDFS rename failed: {response.status_code}"
        )

    return bool(response.json().get("boolean"))


def delete_file(path):
    """HDFS 파일을 지운다. 지웠으면 True, 없었으면 False."""

    response = requests.delete(
        f"{WEBHDFS_URL}/webhdfs/v1{path}",
        params={
            "op": "DELETE",
            "user.name": HDFS_USER,
        },
        timeout=30,
    )

    if response.status_code != 200:
        raise RuntimeError(
            f"HDFS delete failed: {response.status_code}"
        )

    return bool(response.json().get("boolean"))
