#!/usr/bin/env bash
# GitHub 트렌드 스냅샷(data/.gh-output/latest.json)을 새로 만든다. 레포 폴더 어디서 실행해도 된다.
#
#   bash scripts/refresh-gharchive.sh
#
# Spark 컨테이너 하나를 잠깐 띄웠다 지운다. 서비스 compose와 따로 돌아서 배포(deploy.sh)와 서로 영향이 없다.
# 토큰: data/.env의 GHARCHIVE_GITHUB_TOKEN (공개 저장소 읽기 전용). 루트 .env에는 넣지 않는다 (backend에 전달되므로)
# 실패하면 기존 스냅샷이 그대로 남는다. cron 등록은 docs/deploy.md "GitHub 트렌드 스냅샷" 참고
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

IMAGE="wekey-gharchive:3.5.4"
NAME="wekey-gharchive"      # 컨테이너 이름이 고정이라 앞 실행이 안 끝났으면 겹쳐 돌지 않는다
VOLUME="wekey-gharchive"    # 최근 48시간 원본 · Parquet · 언어 캐시
OUTPUT="$ROOT/data/.gh-output"

fail() { printf '갱신 중단: %s\n' "$*" >&2; exit 1; }

running="$(docker ps -q --filter "name=^${NAME}\$")" || fail "Docker에 연결할 수 없습니다."
[[ -z "$running" ]] || { echo "이미 갱신 중이라 건너뜁니다."; exit 0; }

[[ -f data/.env ]] || fail "data/.env가 없습니다."
GHARCHIVE_GITHUB_TOKEN="$(sed -n 's/^GHARCHIVE_GITHUB_TOKEN=//p' data/.env | head -n 1 | tr -d "\r\"'")"
[[ -n "$GHARCHIVE_GITHUB_TOKEN" ]] || fail "data/.env에 GHARCHIVE_GITHUB_TOKEN이 없습니다."
export GHARCHIVE_GITHUB_TOKEN

docker image inspect "$IMAGE" >/dev/null 2>&1 || docker build -t "$IMAGE" data/gharchive

echo "시작: $(date '+%Y-%m-%d %H:%M:%S')"
# 토큰은 값 없이 이름만 넘긴다 (프로세스 목록에 남지 않게). 메모리 상한으로 서비스를 보호한다
docker run --rm --name "$NAME" --user 0 --memory 2g --cpus 1 \
  -e GHARCHIVE_GITHUB_TOKEN \
  -e PYTHONPATH=/opt/gharchive/dags \
  -v "$VOLUME":/work \
  -v "$OUTPUT":/opt/gh-output \
  -v "$ROOT/data/airflow/dags":/opt/gharchive/dags:ro \
  -v "$ROOT/data/gharchive":/opt/gharchive/run:ro \
  "$IMAGE" /opt/spark/bin/spark-submit \
  --master "local[2]" --driver-memory 1200m \
  --conf spark.ui.enabled=false --conf spark.sql.shuffle.partitions=16 \
  --conf spark.log.level=WARN \
  /opt/gharchive/run/refresh.py
echo "완료: $(date '+%Y-%m-%d %H:%M:%S')"
