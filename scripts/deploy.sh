#!/usr/bin/env bash
# 운영 서버 배포 · 재배포. 레포 폴더 어디서 실행해도 된다.
#
#   bash scripts/deploy.sh            # master 최신으로 배포
#   bash scripts/deploy.sh --no-pull  # 코드는 그대로 두고 다시 빌드 · 재시작만
#
# 순서: 사전 확인 → DB 백업 → git pull → 빌드 → 재시작(backend-init이 migrate 등 실행) → 상태 확인
#       → (배포 성공 뒤) 오래된 백업 · 옛 이미지 정리
# 하나라도 실패하면 그 자리에서 멈춘다. 이미 떠 있던 컨테이너는 빌드가 실패하면 그대로 남는다.
# 배포마다 고유한 배포 ID로 start · ok · failed 줄을 backups/deploy-history.tsv에 남긴다 (롤백 때 이 줄을 쓴다)
# 배포는 서버의 한 폴더(~/wekey)에서만 한다. 폴더마다 backups/와 배포 기록이 따로 생기기 때문이다
#
# 마지막 줄의 결과 표시
#   DEPLOY_SUCCEEDED / CLEANUP_SUCCEEDED  배포 · 정리 모두 성공 (종료 코드 0)
#   DEPLOY_SUCCEEDED / CLEANUP_FAILED     서비스는 새 버전으로 정상, 정리만 실패 (종료 코드 0, 경고)
#   DEPLOY_FAILED                         배포 실패 (종료 코드 1). 백업은 지우지 않는다

# 명령 하나라도 실패하면 바로 멈춘다 (-e), 없는 변수는 오류 (-u), 파이프 중간 실패도 실패로 본다 (pipefail)
set -euo pipefail

BRANCH="${DEPLOY_BRANCH:-master}"
BACKUP_KEEP="${BACKUP_KEEP:-7}"
# 서버 안에서 443으로 상태를 확인할 주소 (보통 그대로 둔다)
CHECK_ADDR="${DEPLOY_CHECK_ADDR:-127.0.0.1}"
# 어느 폴더 · 어느 계정에서 실행해도 같은 컨테이너 · DB를 건드리므로 잠금은 서버에 하나만 둔다
# (server-setup.sh가 docker 그룹이 쓸 수 있게 만든다)
LOCK_FILE="${DEPLOY_LOCK:-/var/lib/wekey/deploy.lock}"
PULL=1
[[ "${1:-}" == "--no-pull" ]] && PULL=0

# 어느 폴더에서 실행해도 레포 루트 기준으로 compose · git을 쓰도록 이동한다
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

# 이 스크립트가 만드는 파일(백업 · 기록 · lock)은 소유자만 읽고 쓴다 (폴더 700, 파일 600)
umask 077

# 운영 HTTPS 설정을 항상 겹쳐 쓴다 (.env의 COMPOSE_FILE과 같은 값)
export COMPOSE_FILE="docker-compose.yml:docker-compose.prod.yml"
compose() { docker compose "$@"; }

# compose가 .env를 해석한 최종 설정(JSON)에서 값을 꺼낸다. .env를 직접 읽으면 따옴표 · 주석 · ${변수}
# 처리가 compose와 달라질 수 있어서, 컨테이너가 실제로 받을 값과 같은 값을 쓴다 (비밀값은 출력하지 않음)
#   config_value project                     : compose 프로젝트 이름 (이미지 라벨 · 볼륨 이름 앞부분)
#   config_value volume <볼륨 키>             : 실제 Docker 볼륨 이름 (예: wekey_pgdata)
#   config_value env <서비스> <키>            : 서비스 환경 변수
#   config_value mount <서비스> <컨테이너 경로> : 그 경로에 붙는 서버 폴더
config_value() {
  python3 -c '
import json, sys
cfg = json.load(sys.stdin)
kind, args = sys.argv[1], sys.argv[2:]
if kind == "project":
    print(cfg.get("name") or "")
elif kind == "volume":
    print(((cfg.get("volumes") or {}).get(args[0]) or {}).get("name") or "")
else:
    svc = cfg["services"][args[0]]
    if kind == "env":
        print((svc.get("environment") or {}).get(args[1]) or "")
    else:
        print(next((v["source"] for v in svc.get("volumes", []) if v.get("target") == args[1]), ""))
' "$@" <<<"$compose_json"
}

# 인증서 폴더는 보통 root만 열 수 있어(700) sudo로 확인한다. 읽을 수 있으면 sudo 없이 확인한다
as_root() { if [[ -r "$cert_dir" && -x "$cert_dir" ]]; then "$@"; else sudo "$@"; fi; }

log() { printf '\n==> %s\n' "$*"; }
fail() { printf '\n배포 중단 (%s): %s\n' "$stage" "$*" >&2; exit 1; }

# 배포 ID: 같은 초에 다시 실행해도 겹치지 않게 시각 뒤에 무작위 6자리를 붙인다
deployment_id="$(date +%Y%m%d-%H%M%S)-$(od -An -N3 -tx1 /dev/urandom | tr -d ' \n')"
stage="사전 확인"
history="backups/deploy-history.tsv"
before_sha="-"
backup="-"
started=0    # start 줄을 남겼는지 (이후 실패는 failed 줄로 남긴다)
deployed=0   # 상태 확인까지 통과했는지
tmp_backup=""

# 배포 기록 한 줄: 시각 · 상태 · 배포 전 커밋 · 배포 직전 백업 · 배포 커밋 · 배포 ID
# 앞 다섯 칸은 예전 형식과 같아서, 이 ID 칸이 없는 예전 줄도 그대로 읽힌다
record() {
  printf '%s\t%s\t%s\t%s\t%s\t%s\n' "$(date '+%Y-%m-%d %H:%M:%S')" "$1" "$before_sha" "$backup" \
    "${2:--}" "$deployment_id" >> "$history"
}

# 끝날 때: 덜 만들어진 임시 백업을 지우고, start 뒤에 실패했으면 failed 줄을 남긴다
on_exit() {
  local code=$?
  [[ -n "$tmp_backup" ]] && rm -f -- "$tmp_backup"
  if [[ $started -eq 1 && $deployed -eq 0 ]]; then
    record failed || true
    printf 'DEPLOY_FAILED (배포 ID %s, 단계: %s). 백업은 지우지 않았습니다.\n' "$deployment_id" "$stage" >&2
  fi
  return $code
}
trap on_exit EXIT

# 두 배포가 동시에 돌면 백업 · 빌드 · 재시작이 섞인다. 먼저 잡은 쪽만 진행하고 나머지는 바로 멈춘다
# 잠금은 프로세스가 끝나면(실패 · Ctrl+C 포함) 자동으로 풀린다
[[ -f "$LOCK_FILE" ]] || fail "$LOCK_FILE 이 없습니다. sudo bash scripts/server-setup.sh 를 한 번 실행해 주세요."
# >>: 파일을 비우지 않고 연다 (다른 계정이 만든 잠금 파일도 그룹 쓰기 권한으로 연다)
exec 9>>"$LOCK_FILE"
flock -n 9 || fail "다른 배포나 DB 복원이 진행 중입니다. 끝난 뒤 다시 실행해 주세요."

log "1/6 사전 확인 (배포 ID $deployment_id)"
# 0이나 음수면 정리 단계가 기존 백업을 모두 지운다. 너무 큰 수는 셸 계산이 넘친다. 백업 전에 먼저 막는다
[[ "$BACKUP_KEEP" =~ ^[1-9][0-9]{0,2}$ ]] || fail "BACKUP_KEEP은 1~999 사이의 정수여야 합니다 (지금: $BACKUP_KEEP)."
# 커밋 안 된 수정 · 새 파일이 있으면 master와 다른 코드가 빌드된다. .env · backups/는 .gitignore라 안 잡힌다
dirty="$(git status --porcelain)"
[[ -z "$dirty" ]] || fail "커밋되지 않은 변경이 있습니다. 서버에서는 코드를 고치지 않습니다:
$dirty"
[[ -f .env ]] || fail ".env가 없습니다. cp .env.example .env 후 값을 채워 주세요."
# 설정 JSON을 읽는 데 쓴다 (GCP Ubuntu 이미지에는 기본으로 들어 있다)
command -v python3 >/dev/null || fail "python3가 없습니다. sudo apt-get install -y python3"
# Docker에 붙지 못하면 아래의 컨테이너 조회가 "없음"처럼 보일 수 있어 먼저 확인한다
docker info >/dev/null 2>&1 || fail "Docker에 연결할 수 없습니다 (docker info 실패). Docker가 떠 있는지 확인해 주세요."
# 빌드 전에 compose 파일 · .env 값이 제대로 합쳐지는지 먼저 확인한다
compose_json="$(compose config --format json)" || fail "compose 설정 오류"
project="$(config_value project)"
pg_volume="$(config_value volume pgdata)"
[[ -n "$project" && -n "$pg_volume" ]] || fail "compose 프로젝트 이름 · DB 볼륨 이름을 읽지 못했습니다."
cert_dir="$(config_value mount web /etc/nginx/certs)"
[[ -n "$cert_dir" ]] || fail "web 서비스에 인증서 폴더가 마운트되지 않습니다 (docker-compose.prod.yml 확인)."
# -s: 파일이 있고 비어 있지 않음
as_root test -s "$cert_dir/origin.pem" || fail "$cert_dir/origin.pem 이 없습니다."
as_root test -s "$cert_dir/origin.key" || fail "$cert_dir/origin.key 가 없습니다."

# 개인 키는 소유자만 읽을 수 있어야 한다 (그룹 · 다른 사용자 권한이 하나라도 있으면 중단)
key_mode="$(as_root stat -c '%a' "$cert_dir/origin.key")"
[[ "$key_mode" =~ ^[0-7]00$ ]] || fail "origin.key 권한이 $key_mode 입니다. sudo chmod 600 $cert_dir/origin.key 후 다시 실행해 주세요."

# ALLOWED_HOSTS의 첫 값을 서비스 도메인으로 보고 마지막 상태 확인에 쓴다
domain="$(config_value env backend ALLOWED_HOSTS | cut -d, -f1 | tr -d '[:space:]')"
[[ -n "$domain" ]] || fail ".env의 ALLOWED_HOSTS가 비어 있습니다."

log "2/6 DB 백업"
stage="DB 백업"
mkdir -p backups
# 예전에 만든 폴더 · 파일도 권한을 맞춘다
chmod 700 backups
find backups -maxdepth 1 -type f -exec chmod 600 {} +
before_sha="$(git rev-parse HEAD)"

# 배포 중 migrate가 데이터를 바꾸므로, 기존 DB가 있으면 백업이 성공해야만 배포를 이어 간다
# 조회 명령 자체가 실패한 것과 "정말 없는 것"을 나눈다 (조회 실패를 첫 배포로 보고 백업을 건너뛰지 않게)
running="$(compose ps -q --status running postgres)" \
  || fail "postgres 상태를 조회하지 못했습니다 (docker compose ps 실패). 백업 없이 배포하지 않도록 멈춥니다."
if [[ -z "$running" ]]; then
  existing="$(compose ps -a -q postgres)" || fail "postgres 컨테이너를 조회하지 못했습니다."
  [[ -z "$existing" ]] \
    || fail "postgres 컨테이너가 멈춰 있어 백업할 수 없습니다. docker compose start postgres 후 다시 실행해 주세요."
  volumes="$(docker volume ls -q --filter "name=^${pg_volume}\$")" || fail "Docker 볼륨을 조회하지 못했습니다."
  [[ -z "$volumes" ]] \
    || fail "DB 볼륨($pg_volume)은 있는데 postgres 컨테이너가 없습니다. docker compose up -d postgres 로 띄운 뒤 다시 실행해 주세요 (백업 후 배포)."
  echo "첫 배포: postgres 컨테이너와 DB 볼륨이 모두 없어 백업을 건너뜁니다."
else
  file="backups/wekey-${deployment_id}-${before_sha:0:7}.sql.gz"
  [[ ! -e "$file" ]] || fail "같은 이름의 백업이 이미 있습니다: $file"
  # 먼저 임시 파일(.으로 시작해 백업 목록 wekey-*.sql.gz에 안 잡힘)에 쓰고, 검사를 다 통과하면 이름을 바꾼다
  tmp_backup="$(mktemp backups/.wekey-XXXXXX.sql.gz.partial)"
  # 컨테이너 안의 POSTGRES_USER · POSTGRES_DB를 그대로 쓴다. pipefail이라 pg_dump 실패도 잡힌다
  compose exec -T postgres sh -c 'pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB"' | gzip > "$tmp_backup" \
    || fail "pg_dump가 실패했습니다."
  # 압축 파일이 깨지지 않았고 덤프 끝 표시까지 들어 있는지 확인한다 (디스크 부족 등으로 잘린 백업 방지)
  gzip -t "$tmp_backup" || fail "백업 파일이 손상됐습니다."
  # grep -q를 파이프 끝에 두면 pipefail에서 앞 명령이 SIGPIPE로 실패할 수 있어 입력으로 넘긴다
  grep -q "PostgreSQL database dump complete" < <(gzip -dc "$tmp_backup" | tail -n 5) \
    || fail "백업이 끝까지 저장되지 않았습니다."
  # 같은 파일 시스템 안의 mv는 한 번에 바뀌어, 최종 이름에는 검사를 통과한 파일만 생긴다
  mv -n -- "$tmp_backup" "$file" || true
  [[ ! -e "$tmp_backup" ]] || fail "백업 이름을 확정하지 못했습니다: $file"
  tmp_backup=""
  backup="$file"
  echo "백업: $file ($(du -h "$file" | cut -f1))"
  # 오래된 백업 정리는 배포가 성공한 뒤에만 한다 (실패 · 재시도가 반복돼도 정상 배포의 백업이 남게)
fi

# 롤백할 때 "이 배포 직전의 커밋 · 백업"을 바로 찾도록 남긴다. 최신 백업 파일을 고르면
# 그 뒤에 다시 배포(--no-pull 포함)하며 만든 마이그레이션 이후 백업이 잡힐 수 있다
[[ -f "$history" ]] \
  || printf '시각\t상태\t배포 전 커밋\t배포 직전 백업\t배포 커밋\t배포 ID\n' > "$history"
record start
started=1
echo "롤백 기준: 커밋 ${before_sha:0:7}, 백업 $backup"

log "3/6 코드 받기 ($BRANCH)"
stage="코드 받기"
if [[ $PULL -eq 1 ]]; then
  current="$(git rev-parse --abbrev-ref HEAD)"
  [[ "$current" == "$BRANCH" ]] || fail "지금 브랜치가 $current 입니다. git switch $BRANCH 후 다시 실행해 주세요."
  # --ff-only: 서버에서 실수로 만든 커밋이 있으면 병합하지 않고 멈춘다 (서버 코드는 항상 master와 같게)
  git pull --ff-only origin "$BRANCH"
else
  echo "--no-pull: 건너뜀"
fi
echo "배포 커밋: $(git log -1 --format='%h %s')"

log "4/6 이미지 빌드"
stage="이미지 빌드"
# 먼저 빌드만 한다. 빌드가 실패하면 여기서 멈추고, 지금 떠 있는 컨테이너는 그대로 서비스된다
compose build

log "5/6 재시작"
stage="재시작"
# backend-init(migrate · sync_skills · sync_companies · collectstatic)이 실패하면 여기서 멈춘다
# 바뀐 서비스만 새 이미지로 다시 만든다. --remove-orphans: compose에서 빠진 옛 컨테이너 정리
compose up -d --remove-orphans || {
  compose logs --tail=50 backend-init backend
  fail "컨테이너 시작 실패. 위 로그를 확인해 주세요."
}

log "6/6 상태 확인 (https://$domain)"
stage="상태 확인"
# 서버 안에서 443으로 바로 확인한다. Origin 인증서는 Cloudflare 전용이라 -k로 검증을 건너뛴다
http_code() {
  curl -sk -o /dev/null -w '%{http_code}' --max-time 10 --resolve "$domain:443:$CHECK_ADDR" \
    "https://$domain$1" || true
}

ok=0
# 2초 간격으로 최대 60초 기다린다. 관리자 로그인 화면이 200이면 nginx → backend까지 살아 있다는 뜻
# (이 화면은 DB를 읽지 않아 DB가 끊겨도 200이 나온다. DB는 아래에서 따로 확인한다)
for _ in $(seq 1 30); do
  code="$(http_code /django-admin/login/)"
  if [[ "$code" == "200" ]]; then ok=1; break; fi
  sleep 2
done
compose ps
if [[ $ok -ne 1 ]]; then
  compose logs --tail=50 backend web
  fail "응답 확인 실패 (마지막 코드: ${code:-없음})"
fi

# 대표 API: 로그인 없이 열리는 직군 목록. nginx → backend → DB(ORM)까지 실제 API 경로로 확인한다
code="$(http_code /api/v1/job-roles/)"
[[ "$code" == "200" ]] || { compose logs --tail=50 backend; fail "대표 API(/api/v1/job-roles/) 응답 $code"; }

# backend 컨테이너의 설정 그대로 확인한다
# - SELECT 1: DB 접속 · 인증이 되는지
# - migrate --check: django_migrations를 읽어, 적용 안 된 마이그레이션이 있으면 실패
# - 채널 레이어: Redis에 메시지를 보내고 다시 받아 본다 (채팅 실시간 전달이 쓰는 길)
compose exec -T backend python manage.py shell -c \
  "from django.db import connection; connection.cursor().execute('SELECT 1')" \
  || { compose logs --tail=50 backend; fail "DB 질의 실패"; }
compose exec -T backend python manage.py migrate --check \
  || fail "적용되지 않은 마이그레이션이 있습니다."
compose exec -T backend python manage.py shell -c "
import asyncio
from channels.layers import get_channel_layer

async def main():
    layer = get_channel_layer()
    channel = await layer.new_channel()
    await layer.send(channel, {'type': 'deploy.check'})
    message = await asyncio.wait_for(layer.receive(channel), timeout=5)
    assert message['type'] == 'deploy.check'

asyncio.run(main())
" || { compose logs --tail=50 backend; fail "Redis 채널 레이어 확인 실패 (채팅 실시간 전달 불가)"; }

deployed=1
record ok "$(git rev-parse HEAD)"
printf '\n배포 완료: https://%s (배포 ID %s)\n' "$domain" "$deployment_id"

# ── 여기부터는 정리. 실패해도 배포는 성공으로 두고 경고만 한다 ──
stage="정리"

# 오래된 백업은 최근 BACKUP_KEEP개만 남긴다. 단, 최근 BACKUP_KEEP번 "성공한 배포"의 배포 직전 백업은
# 개수와 상관없이 남긴다 (실패한 배포 시도의 백업이 많아도 롤백 기준 백업이 밀려 지워지지 않게)
prune_backups() {
  local protected files file count=0
  protected="$(awk -F'\t' '$2 == "ok" && $4 != "-" { print $4 }' "$history" | tail -n "$BACKUP_KEEP")" \
    || return 1
  # shellcheck disable=SC2012  # 파일 이름은 이 스크립트가 만든 형식뿐이다
  files="$(ls -1t backups/wekey-*.sql.gz 2>/dev/null || true)"
  while IFS= read -r file; do
    [[ -n "$file" ]] || continue
    count=$((count + 1))
    [[ $count -le $BACKUP_KEEP ]] && continue
    grep -qxF -- "$file" <<<"$protected" && continue
    rm -- "$file" || return 1
  done <<<"$files"
}

cleanup_ok=1
prune_backups || { echo "경고: 오래된 백업 정리 실패" >&2; cleanup_ok=0; }
# 새 이미지로 바뀐 뒤 이름이 없어진 옛 이미지 중 이 compose 프로젝트 라벨인 것만 정리한다
# (같은 서버의 다른 프로젝트 · 데이터 파이프라인 이미지는 건드리지 않음)
docker image prune -f --filter "label=com.docker.compose.project=$project" >/dev/null \
  || { echo "경고: 옛 이미지 정리 실패" >&2; cleanup_ok=0; }

if [[ $cleanup_ok -eq 1 ]]; then
  echo "DEPLOY_SUCCEEDED / CLEANUP_SUCCEEDED"
else
  record cleanup_failed "$(git rev-parse HEAD)" || true
  echo "DEPLOY_SUCCEEDED / CLEANUP_FAILED (서비스는 정상입니다. 정리는 다음 배포 때 다시 합니다)" >&2
fi
