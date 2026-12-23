"""Airflow · HDFS 없이 한 컨테이너에서 GitHub 트렌드 스냅샷을 새로 만든다.

집계 · 언어 조회는 airflow/dags의 gharchive_job · gharchive_metadata를 그대로 쓰고,
원본 수집만 WebHDFS 대신 로컬 볼륨(GH_WORK)에 한다. 실패하면 기존 latest.json을 건드리지 않는다.
"""

import gzip
import json
import os
import shutil
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

import requests
from gharchive_job import HOUR, aggregate, raw_path

SOURCE = "https://data.gharchive.org/"
WINDOW_HOURS = 48
# 원본은 정각이 지나고 조금 뒤에 올라온다. 이보다 오래 새 파일이 없으면 원본 쪽 장애로 본다
MAX_LAG_HOURS = 12


def source_url(hour):
    return SOURCE + raw_path(hour).rsplit("/", 1)[-1]


def latest_end(now, exists):
    """원본이 올라온 가장 최근 시각의 끝 경계."""
    end = now.replace(minute=0, second=0, microsecond=0)
    for _ in range(MAX_LAG_HOURS):
        if exists(end - HOUR):
            return end
        end -= HOUR
    raise RuntimeError(f"최근 {MAX_LAG_HOURS}시간 안에 올라온 원본이 없습니다")


def window(end):
    return [end - HOUR * i for i in range(WINDOW_HOURS, 0, -1)]


def is_published(hour):
    response = requests.head(source_url(hour), timeout=20)
    if response.status_code == 404:
        return False
    response.raise_for_status()
    return True


def download(hour, root):
    target = root / raw_path(hour).lstrip("/")
    if target.exists():
        return
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_name(target.name + ".part")
    with requests.get(source_url(hour), stream=True, timeout=(10, 120)) as response:
        response.raise_for_status()
        with tmp.open("wb") as out:
            for chunk in response.iter_content(1024 * 1024):
                out.write(chunk)
    # 끝까지 풀어 봐서 잘린 파일을 거른다. 검사를 통과한 파일만 최종 이름이 된다
    with gzip.open(tmp) as archive:
        if not json.loads(archive.readline()).get("id"):
            raise ValueError(f"원본 형식이 다릅니다: {target.name}")
        while archive.read(1024 * 1024):
            pass
    os.replace(tmp, target)


def prune(root, end):
    """집계 구간을 벗어난 원본 · Parquet을 지운다 (디스크가 계속 늘지 않게)."""
    hours = window(end)
    raw = {root / raw_path(hour).lstrip("/") for hour in hours}
    for path in root.glob("raw/gharchive/dt=*/*"):
        if path not in raw:
            path.unlink()
    parquet = {f"{hour:%Y%m%d%H}" for hour in hours}
    for path in root.glob("processed/gharchive/v2/*"):
        if path.name not in parquet:
            shutil.rmtree(path)


def lookup_languages(candidates, resolve=None):
    if resolve is None:
        from gharchive_metadata import resolve
    labels, stats = resolve(candidates)
    # 토큰이 만료되면 모든 언어가 비는데, 그 결과로 정상 스냅샷을 덮어쓰지 않는다
    if not labels:
        raise RuntimeError("저장소 언어를 하나도 확인하지 못했습니다. GitHub 토큰을 확인해 주세요")
    return labels, stats


def main():
    if not os.getenv("GHARCHIVE_GITHUB_TOKEN"):
        raise SystemExit("GHARCHIVE_GITHUB_TOKEN이 없습니다")
    root = Path(os.getenv("GH_WORK", "/work"))
    os.environ["GH_FS"] = root.as_uri()
    os.environ.setdefault("GH_METADATA_CACHE", str(root / "cache.sqlite3"))
    end = latest_end(datetime.now(timezone.utc), is_published)
    with ThreadPoolExecutor(4) as pool:
        list(pool.map(lambda hour: download(hour, root), window(end)))
    print("GH_COLLECTED", end.isoformat(), flush=True)
    aggregate(end, lookup_languages)
    prune(root, end)


if __name__ == "__main__":
    main()
