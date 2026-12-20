#!/usr/bin/env bash
# 운영 서버 배포 · 재배포. 레포 폴더 어디서 실행해도 된다.
#
#   bash scripts/deploy.sh            # master 최신으로 배포
#   bash scripts/deploy.sh --no-pull  # 코드는 그대로 두고 다시 빌드 · 재시작만
#
# 순서: 사전 확인 → DB 백업 → git pull → 설정 다시 확인 → 빌드 → 재시작(backend-init이 migrate 등 실행)
#       → 상태 확인 → (배포 성공 뒤) 오래된 백업 · 옛 이미지 정리
# 하나라도 실패하면 그 자리에서 멈춘다. 이미 떠 있던 컨테이너는 빌드가 실패하면 그대로 남는다.
# 배포마다 고유한 배포 ID로 start · ok · failed 줄을 backups/deploy-history.tsv에 남긴다 (롤백 때 이 줄을 쓴다)
# 롤백 기준 커밋은 git HEAD가 아니라 "지금 서비스 중인 backend 이미지의 커밋"이다
# (pull 뒤 빌드가 실패하면 HEAD만 앞서 나가 실제 서비스 버전과 달라지기 때문)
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
PULL=1
[[ "${1:-}" == "--no-pull" ]] && PULL=0

# 어느 폴더에서 실행해도 레포 루트 기준으로 compose · git을 쓰도록 이동한다
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

# 이 스크립트가 만드는 파일(백업 · 기록 · lock)은 소유자만 읽고 쓴다 (폴더 700, 파일 600). git pull만 예외 (3/7 참고)
umask 077

fail() { printf '\n배포 중단 (%s): %s\n' "$stage" "$*" >&2; exit 1; }

# shellcheck source=lib/common.sh
source "$ROOT/scripts/lib/common.sh"

# 인증서 폴더는 보통 root만 열 수 있어(700) sudo로 확인한다. 읽을 수 있으면 sudo 없이 확인한다
as_root() { if [[ -r "$cert_dir" && -x "$cert_dir" ]]; then "$@"; else sudo "$@"; fi; }

# 인증서 파일이 있는지, 개인 키는 소유자만 읽는지 확인한다
check_cert() {
  # sudo 명령에 들어가는 경로라 절대 경로 · 안전한 문자만 받는다 (값은 항상 따옴표로 넘겨 셸이 해석하지 않는다)
  [[ "$cert_dir" =~ ^/[A-Za-z0-9._/-]+$ ]] || fail "인증서 폴더 경로가 올바르지 않습니다: $cert_dir"
  # -s: 파일이 있고 비어 있지 않음
  as_root test -s "$cert_dir/origin.pem" || fail "$cert_dir/origin.pem 이 없습니다."
  as_root test -s "$cert_dir/origin.key" || fail "$cert_dir/origin.key 가 없습니다."
  # 그룹 · 다른 사용자 권한이 하나라도 있으면 중단
  local key_mode
  key_mode="$(as_root stat -c '%a' "$cert_dir/origin.key")"
  [[ "$key_mode" =~ ^[0-7]00$ ]] || fail "origin.key 권한이 $key_mode 입니다. sudo chmod 600 $cert_dir/origin.key 후 다시 실행해 주세요."
}

# compose 설정 · .env · 인증서를 확인하고 값을 꺼내 둔다. git pull로 compose 파일이 바뀔 수 있어 pull 뒤에 한 번 더 부른다
check_config() {
  # 빌드 전에 compose 파일 · .env 값이 제대로 합쳐지는지 먼저 확인한다
  load_config
  project="$(config_value project)"
  pg_volume="$(config_value volume pgdata)"
  [[ -n "$project" && -n "$pg_volume" ]] || fail "compose 프로젝트 이름 · DB 볼륨 이름을 읽지 못했습니다."
  backend_image="$(config_value image backend)"
  [[ -n "$backend_image" ]] || fail "backend 이미지 이름을 읽지 못했습니다."
  cert_dir="$(config_value mount web /etc/nginx/certs)"
  [[ -n "$cert_dir" ]] || fail "web 서비스에 인증서 폴더가 마운트되지 않습니다 (docker-compose.prod.yml 확인)."
  check_cert
  domain="$(service_domain)"
}

# 배포 ID: 같은 초에 다시 실행해도 겹치지 않게 시각 뒤에 무작위 6자리를 붙인다
deployment_id="$(date +%Y%m%d-%H%M%S)-$(od -An -N3 -tx1 /dev/urandom | tr -d ' \n')"
stage="사전 확인"
history="backups/deploy-history.tsv"
before_sha="-"   # 롤백 기준: 배포 전 서비스 중이던 backend 이미지의 커밋
before_head="-"  # 참고: 배포 전 git HEAD (빌드 실패 뒤 재시도면 before_sha보다 앞서 있을 수 있다)
backup="-"
started=0    # start 줄을 남겼는지 (이후 실패는 failed 줄로 남긴다)
deployed=0   # 상태 확인까지 통과했는지

# 배포 기록 한 줄: 시각 · 상태 · 롤백 기준 커밋(서비스 중이던 이미지) · 배포 직전 백업 · 배포 커밋 · 배포 ID · 배포 전 git HEAD
# 앞 여섯 칸은 예전 형식과 같아서, 뒤 칸이 없는 예전 줄도 그대로 읽힌다
record() {
  printf '%s\t%s\t%s\t%s\t%s\t%s\t%s\n' "$(date '+%Y-%m-%d %H:%M:%S')" "$1" "$before_sha" "$backup" \
    "${2:--}" "$deployment_id" "$before_head" >> "$history"
}

# 끝날 때: 중간에 끊긴 임시 백업을 지우고, start 뒤에 실패했으면 failed 줄을 남긴다
# (잠금을 잡았을 때만. 잠금을 못 잡았으면 다른 작업이 쓰는 중일 수 있다)
on_exit() {
  local code=$?
  # 임시 백업은 잠금을 잡은 작업만 만들므로, 잠금을 쥔 지금 남은 것은 이 배포나 예전에 끊긴 작업의 찌꺼기뿐이다
  [[ ${HAVE_LOCK:-0} -eq 1 ]] && rm -f -- backups/.wekey-*.sql.gz.partial 2>/dev/null || true
  if [[ $started -eq 1 && $deployed -eq 0 ]]; then
    record failed || true
    printf 'DEPLOY_FAILED (배포 ID %s, 단계: %s). 백업은 지우지 않았습니다.\n' "$deployment_id" "$stage" >&2
  fi
  return $code
}
trap on_exit EXIT

# 두 배포가 동시에 돌면 백업 · 빌드 · 재시작이 섞인다. 먼저 잡은 쪽만 진행하고 나머지는 바로 멈춘다
# 잠금 파일은 common.sh의 LOCK_FILE (기본 /var/lib/wekey/deploy.lock, restore-db.sh와 같은 파일)
take_lock

log "1/7 사전 확인 (배포 ID $deployment_id)"
# 0이나 음수면 정리 단계가 기존 백업을 모두 지운다. 너무 큰 수는 셸 계산이 넘친다. 백업 전에 먼저 막는다
[[ "$BACKUP_KEEP" =~ ^[1-9][0-9]{0,2}$ ]] || fail "BACKUP_KEEP은 1~999 사이의 정수여야 합니다 (지금: $BACKUP_KEEP)."
require_clean_tree
[[ -f .env ]] || fail ".env가 없습니다. cp .env.example .env 후 값을 채워 주세요."
# 설정 JSON을 읽는 데 쓴다 (GCP Ubuntu 이미지에는 기본으로 들어 있다)
command -v python3 >/dev/null || fail "python3가 없습니다. sudo apt-get install -y python3"
# Docker에 붙지 못하면 아래의 컨테이너 조회가 "없음"처럼 보일 수 있어 먼저 확인한다
docker info >/dev/null 2>&1 || fail "Docker에 연결할 수 없습니다 (docker info 실패). Docker가 떠 있는지 확인해 주세요."
check_config

log "2/7 DB 백업"
stage="DB 백업"
mkdir -p backups
# 예전에 만든 폴더 · 파일도 권한을 맞춘다
chmod 700 backups
find backups -maxdepth 1 -type f -exec chmod 600 {} +
before_head="$(git rev-parse HEAD)"

# 롤백 기준 커밋: 지금 서비스 중인 backend 컨테이너 이미지의 커밋 라벨
running_image="$(running_backend_image)" || fail "backend 컨테이너를 조회하지 못했습니다 (docker compose ps 실패)."
if [[ -n "$running_image" ]]; then
  before_sha="$(image_commit "$running_image" || true)"
  if [[ -z "$before_sha" ]]; then
    # 커밋 라벨을 붙이기 전에 빌드한 이미지 (이 변경 이후 첫 배포 한 번만)
    before_sha="$before_head"
    echo "경고: 서비스 중인 backend 이미지에 커밋 라벨이 없어 git HEAD(${before_head:0:7})를 롤백 기준으로 기록합니다." >&2
  fi
else
  before_sha="$before_head"
  echo "서비스 중인 backend 컨테이너가 없어 git HEAD(${before_head:0:7})를 롤백 기준으로 기록합니다."
fi
if [[ "$before_sha" != "$before_head" ]]; then
  echo "참고: git HEAD(${before_head:0:7})가 서비스 중인 이미지(${before_sha:0:7})와 다릅니다 (지난 배포가 빌드 · 시작 단계에서 실패)."
fi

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
  # 파일 이름의 커밋도 롤백 기준(서비스 중이던 이미지)으로 붙인다
  file="backups/wekey-${deployment_id}-${before_sha:0:7}.sql.gz"
  backup_db "$file" || fail "DB 백업 실패."
  backup="$file"
  # 오래된 백업 정리는 배포가 성공한 뒤에만 한다 (실패 · 재시도가 반복돼도 정상 배포의 백업이 남게)
fi

# 롤백할 때 "이 배포 직전의 커밋 · 백업"을 바로 찾도록 남긴다. 최신 백업 파일을 고르면
# 그 뒤에 다시 배포(--no-pull 포함)하며 만든 마이그레이션 이후 백업이 잡힐 수 있다
[[ -f "$history" ]] \
  || printf '시각\t상태\t롤백 기준 커밋\t배포 직전 백업\t배포 커밋\t배포 ID\t배포 전 git HEAD\n' > "$history"
record start
started=1
echo "롤백 기준: 커밋 ${before_sha:0:7} (서비스 중이던 이미지), 백업 $backup"

log "3/7 코드 받기 ($BRANCH)"
stage="코드 받기"
if [[ $PULL -eq 1 ]]; then
  current="$(git rev-parse --abbrev-ref HEAD)"
  [[ "$current" == "$BRANCH" ]] || fail "지금 브랜치가 $current 입니다. git switch $BRANCH 후 다시 실행해 주세요."
  # --ff-only: 서버에서 실수로 만든 커밋이 있으면 병합하지 않고 멈춘다 (서버 코드는 항상 master와 같게)
  # 받은 코드는 이미지에 그대로 COPY되고 컨테이너는 root가 아닌 app 사용자로 돈다.
  # 위의 umask 077이 적용되면 새 파일이 600이 되어 컨테이너가 못 읽으니, pull만 기본 권한(022)으로 실행한다
  (umask 022 && git pull --ff-only origin "$BRANCH")
else
  echo "--no-pull: 건너뜀"
fi
deploy_sha="$(git rev-parse HEAD)"
echo "배포 커밋: $(git log -1 --format='%h %s')"

log "4/7 설정 다시 확인"
stage="설정 확인"
# 받은 코드에서 compose 파일 · nginx 설정이 바뀌었을 수 있다. 바뀐 설정으로 .env · 인증서 · 도메인을 다시 확인한다
check_config
echo "compose 설정 · 인증서 · 도메인($domain) 확인"

log "5/7 이미지 빌드"
stage="이미지 빌드"
# 먼저 빌드만 한다. 빌드가 실패하면 여기서 멈추고, 지금 떠 있는 컨테이너는 그대로 서비스된다
# backend 이미지에 배포 커밋을 라벨로 남긴다 (다음 배포 · 복원이 서비스 중인 버전을 알 수 있게)
GIT_SHA="$deploy_sha" compose build
[[ "$(image_commit "$backend_image" || true)" == "$deploy_sha" ]] \
  || fail "빌드한 backend 이미지의 커밋 라벨이 ${deploy_sha:0:7}와 다릅니다."

log "6/7 재시작"
stage="재시작"
# backend-init(migrate · sync_skills · sync_companies · collectstatic)이 실패하면 여기서 멈춘다
# 바뀐 서비스만 새 이미지로 다시 만든다. --remove-orphans: compose에서 빠진 옛 컨테이너 정리
compose up -d --remove-orphans || {
  compose logs --tail=50 backend-init backend
  fail "컨테이너 시작 실패. 위 로그를 확인해 주세요."
}

log "7/7 상태 확인 (https://$domain)"
stage="상태 확인"
compose ps
# 서비스 중인 backend가 방금 빌드한 커밋인지
running_image="$(running_backend_image)" || fail "backend 컨테이너를 조회하지 못했습니다."
[[ -n "$running_image" && "$(image_commit "$running_image" || true)" == "$deploy_sha" ]] \
  || fail "서비스 중인 backend 이미지가 배포 커밋(${deploy_sha:0:7})이 아닙니다."
# 1. 관리자 로그인 화면 200 (nginx → backend, 최대 60초), 2. 대표 API 200 (nginx → backend → DB, 최대 10초)
check_http || { compose logs --tail=50 backend web; fail "HTTP 확인 실패"; }
# 3. backend 컨테이너 설정 그대로 SELECT 1 · migrate --check
check_backend_db || { compose logs --tail=50 backend; fail "DB 질의 또는 마이그레이션 확인 실패"; }
# 4. Redis 채널 레이어 (채팅 실시간 전달이 쓰는 길)
check_channel_layer || { compose logs --tail=50 backend; fail "Redis 채널 레이어 확인 실패 (채팅 실시간 전달 불가)"; }

deployed=1
record ok "$deploy_sha"
printf '\n배포 완료: https://%s (배포 ID %s, 커밋 %s)\n' "$domain" "$deployment_id" "${deploy_sha:0:7}"

# ── 여기부터는 정리. 실패해도 배포는 성공으로 두고 경고만 한다 ──
stage="정리"

# 오래된 백업은 최근 BACKUP_KEEP개만 남긴다. 단, 최근 BACKUP_KEEP번 "성공한 배포"의 배포 직전 백업은
# 개수와 상관없이 남긴다 (실패한 배포 시도의 백업이 많아도 롤백 기준 백업이 밀려 지워지지 않게)
# 되살리기 취소 전 백업(before-undo-*)은 이름이 달라 여기서 지우지 않는다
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
  record cleanup_failed "$deploy_sha" || true
  echo "DEPLOY_SUCCEEDED / CLEANUP_FAILED (서비스는 정상입니다. 정리는 다음 배포 때 다시 합니다)" >&2
fi
