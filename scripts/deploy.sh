#!/usr/bin/env bash
# 운영 서버 배포 · 재배포. 레포 폴더 어디서 실행해도 된다.
#
#   bash scripts/deploy.sh            # master 최신으로 배포
#   bash scripts/deploy.sh --no-pull  # 코드는 그대로 두고 다시 빌드 · 재시작만
#
# 순서: 사전 확인 → DB 백업 → git pull → 빌드 → 재시작(backend-init이 migrate 등 실행) → 상태 확인
# 하나라도 실패하면 그 자리에서 멈춘다. 이미 떠 있던 컨테이너는 빌드가 실패하면 그대로 남는다.
# 배포마다 "배포 전 커밋 · 배포 직전 백업"을 backups/deploy-history.tsv에 남긴다 (롤백 때 이 줄을 쓴다)
# 배포는 서버의 한 폴더(~/wekey)에서만 한다. 폴더마다 backups/와 배포 기록이 따로 생기기 때문이다

# 명령 하나라도 실패하면 바로 멈춘다 (-e), 없는 변수는 오류 (-u), 파이프 중간 실패도 실패로 본다 (pipefail)
set -euo pipefail

BRANCH="${DEPLOY_BRANCH:-master}"
BACKUP_KEEP="${BACKUP_KEEP:-7}"
# compose 프로젝트 이름이 wekey로 고정이라, 어느 폴더 · 어느 계정에서 실행해도 같은 컨테이너 · DB를 건드린다
# 그래서 잠금은 폴더가 아니라 서버에 하나만 둔다 (server-setup.sh가 docker 그룹이 쓸 수 있게 만든다)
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
#   config_value env <서비스> <키>        : 서비스 환경 변수
#   config_value mount <서비스> <컨테이너 경로> : 그 경로에 붙는 서버 폴더
config_value() {
  python3 -c '
import json, sys
kind, service, key = sys.argv[1:4]
svc = json.load(sys.stdin)["services"][service]
if kind == "env":
    print((svc.get("environment") or {}).get(key) or "")
else:
    print(next((v["source"] for v in svc.get("volumes", []) if v.get("target") == key), ""))
' "$@" <<<"$compose_json"
}

log() { printf '\n==> %s\n' "$*"; }
fail() { printf '\n배포 중단: %s\n' "$*" >&2; exit 1; }

# 두 배포가 동시에 돌면 백업 · 빌드 · 재시작이 섞인다. 먼저 잡은 쪽만 진행하고 나머지는 바로 멈춘다
# 잠금은 프로세스가 끝나면(실패 · Ctrl+C 포함) 자동으로 풀린다
[[ -f "$LOCK_FILE" ]] || fail "$LOCK_FILE 이 없습니다. sudo bash scripts/server-setup.sh 를 한 번 실행해 주세요."
# >>: 파일을 비우지 않고 연다 (다른 계정이 만든 잠금 파일도 그룹 쓰기 권한으로 연다)
exec 9>>"$LOCK_FILE"
flock -n 9 || fail "다른 배포나 DB 복원이 진행 중입니다. 끝난 뒤 다시 실행해 주세요."

# 백업 중 실패하면 덜 만들어진 임시 파일을 지운다 (정상 백업 목록에 섞이지 않게)
tmp_backup=""
cleanup() { [[ -n "$tmp_backup" ]] && rm -f -- "$tmp_backup"; return 0; }
trap cleanup EXIT

log "1/6 사전 확인"
# 0이나 음수면 아래 정리 단계가 기존 백업을 모두 지운다. 너무 큰 수는 셸 계산이 넘친다. 백업 전에 먼저 막는다
[[ "$BACKUP_KEEP" =~ ^[1-9][0-9]{0,2}$ ]] || fail "BACKUP_KEEP은 1~999 사이의 정수여야 합니다 (지금: $BACKUP_KEEP)."
# 커밋 안 된 수정 · 새 파일이 있으면 master와 다른 코드가 빌드된다. .env · backups/는 .gitignore라 안 잡힌다
dirty="$(git status --porcelain)"
[[ -z "$dirty" ]] || fail "커밋되지 않은 변경이 있습니다. 서버에서는 코드를 고치지 않습니다:
$dirty"
[[ -f .env ]] || fail ".env가 없습니다. cp .env.example .env 후 값을 채워 주세요."
# 설정 JSON을 읽는 데 쓴다 (GCP Ubuntu 이미지에는 기본으로 들어 있다)
command -v python3 >/dev/null || fail "python3가 없습니다. sudo apt-get install -y python3"
# 빌드 전에 compose 파일 · .env 값이 제대로 합쳐지는지 먼저 확인한다
compose_json="$(compose config --format json)" || fail "compose 설정 오류"
cert_dir="$(config_value mount web /etc/nginx/certs)"
[[ -n "$cert_dir" ]] || fail "web 서비스에 인증서 폴더가 마운트되지 않습니다 (docker-compose.prod.yml 확인)."
# 인증서 폴더는 root만 읽을 수 있어서(700) sudo로 확인한다. -s: 파일이 있고 비어 있지 않음
sudo test -s "$cert_dir/origin.pem" || fail "$cert_dir/origin.pem 이 없습니다."
sudo test -s "$cert_dir/origin.key" || fail "$cert_dir/origin.key 가 없습니다."

# 개인 키는 소유자만 읽을 수 있어야 한다 (그룹 · 다른 사용자 권한이 하나라도 있으면 중단)
key_mode="$(sudo stat -c '%a' "$cert_dir/origin.key")"
[[ "$key_mode" =~ ^[0-7]00$ ]] || fail "origin.key 권한이 $key_mode 입니다. sudo chmod 600 $cert_dir/origin.key 후 다시 실행해 주세요."

# ALLOWED_HOSTS의 첫 값을 서비스 도메인으로 보고 마지막 상태 확인에 쓴다
domain="$(config_value env backend ALLOWED_HOSTS | cut -d, -f1 | tr -d '[:space:]')"
[[ -n "$domain" ]] || fail ".env의 ALLOWED_HOSTS가 비어 있습니다."

log "2/6 DB 백업"
mkdir -p backups
# 예전에 만든 폴더 · 파일도 권한을 맞춘다
chmod 700 backups
find backups -maxdepth 1 -type f -exec chmod 600 {} +
before_sha="$(git rev-parse HEAD)"
backup="-"
# 배포 중 migrate가 데이터를 바꾸므로, DB가 떠 있으면 배포 전에 먼저 덤프해 둔다
if [[ -n "$(compose ps -q postgres 2>/dev/null)" ]]; then
  file="backups/wekey-$(date +%Y%m%d-%H%M%S)-${before_sha:0:7}.sql.gz"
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

  # 오래된 백업은 최근 BACKUP_KEEP개만 남긴다
  # shellcheck disable=SC2012  # 파일 이름은 이 스크립트가 만든 날짜 형식뿐이다
  ls -1t backups/wekey-*.sql.gz | tail -n +"$((BACKUP_KEEP + 1))" | xargs -r rm --
else
  echo "postgres가 아직 없어 건너뜀 (첫 배포)"
fi

# 롤백할 때 "이 배포 직전의 커밋 · 백업"을 바로 찾도록 남긴다. 최신 백업 파일을 고르면
# 그 뒤에 다시 배포(--no-pull 포함)하며 만든 마이그레이션 이후 백업이 잡힐 수 있다
history="backups/deploy-history.tsv"
[[ -f "$history" ]] || printf '시각\t상태\t배포 전 커밋\t배포 직전 백업\t배포 커밋\n' > "$history"
started_at="$(date '+%Y-%m-%d %H:%M:%S')"
printf '%s\tstart\t%s\t%s\t-\n' "$started_at" "$before_sha" "$backup" >> "$history"
echo "롤백 기준: 커밋 ${before_sha:0:7}, 백업 $backup"

log "3/6 코드 받기 ($BRANCH)"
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
# 먼저 빌드만 한다. 빌드가 실패하면 여기서 멈추고, 지금 떠 있는 컨테이너는 그대로 서비스된다
compose build

log "5/6 재시작"
# backend-init(migrate · sync_skills · sync_companies · collectstatic)이 실패하면 여기서 멈춘다
# 바뀐 서비스만 새 이미지로 다시 만든다. --remove-orphans: compose에서 빠진 옛 컨테이너 정리
compose up -d --remove-orphans || {
  compose logs --tail=50 backend-init backend
  fail "컨테이너 시작 실패. 위 로그를 확인해 주세요."
}

log "6/6 상태 확인 (https://$domain)"
ok=0
# 2초 간격으로 최대 60초 기다린다. 관리자 로그인 화면이 200이면 nginx → backend까지 살아 있다는 뜻
# (이 화면은 DB를 읽지 않아 DB가 끊겨도 200이 나온다. DB는 아래에서 따로 확인한다)
for _ in $(seq 1 30); do
  # 서버 안에서 443으로 바로 확인. Origin 인증서는 Cloudflare 전용이라 -k로 검증을 건너뛴다
  code="$(curl -sk -o /dev/null -w '%{http_code}' --resolve "$domain:443:127.0.0.1" \
    "https://$domain/django-admin/login/" || true)"
  if [[ "$code" == "200" ]]; then ok=1; break; fi
  sleep 2
done
compose ps
if [[ $ok -ne 1 ]]; then
  compose logs --tail=50 backend web
  fail "응답 확인 실패 (마지막 코드: ${code:-없음})"
fi

# Readiness: backend 컨테이너의 설정으로 실제 DB에 질의한다
# - SELECT 1: DB 접속 · 인증이 되는지
# - migrate --check: django_migrations를 읽어, 적용 안 된 마이그레이션이 있으면 실패
compose exec -T backend python manage.py shell -c \
  "from django.db import connection; connection.cursor().execute('SELECT 1')" \
  || { compose logs --tail=50 backend; fail "DB 질의 실패"; }
compose exec -T backend python manage.py migrate --check \
  || fail "적용되지 않은 마이그레이션이 있습니다."

printf '%s\tok\t%s\t%s\t%s\n' "$started_at" "$before_sha" "$backup" "$(git rev-parse HEAD)" >> "$history"

# 새 이미지로 바뀐 뒤 이름이 없어진 옛 wekey 이미지만 정리한다. compose가 빌드한 이미지에 붙이는
# 프로젝트 라벨로 거른다 (같은 서버의 다른 프로젝트 · 데이터 파이프라인 이미지는 건드리지 않음)
docker image prune -f --filter "label=com.docker.compose.project=wekey" >/dev/null

printf '\n배포 완료: https://%s\n' "$domain"
