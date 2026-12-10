#!/usr/bin/env bash
# 운영 서버 배포 · 재배포. 레포 폴더 어디서 실행해도 된다.
#
#   bash scripts/deploy.sh            # master 최신으로 배포
#   bash scripts/deploy.sh --no-pull  # 코드는 그대로 두고 다시 빌드 · 재시작만
#
# 순서: 사전 확인 → DB 백업 → git pull → 빌드 → 재시작(backend-init이 migrate 등 실행) → 상태 확인
# 하나라도 실패하면 그 자리에서 멈춘다. 이미 떠 있던 컨테이너는 빌드가 실패하면 그대로 남는다.

# 명령 하나라도 실패하면 바로 멈춘다 (-e), 없는 변수는 오류 (-u), 파이프 중간 실패도 실패로 본다 (pipefail)
set -euo pipefail

BRANCH="${DEPLOY_BRANCH:-master}"
BACKUP_KEEP="${BACKUP_KEEP:-7}"
PULL=1
[[ "${1:-}" == "--no-pull" ]] && PULL=0

# 어느 폴더에서 실행해도 레포 루트 기준으로 compose · git을 쓰도록 이동한다
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

# 운영 HTTPS 설정을 항상 겹쳐 쓴다 (.env의 COMPOSE_FILE과 같은 값)
export COMPOSE_FILE="docker-compose.yml:docker-compose.prod.yml"
compose() { docker compose "$@"; }

# .env에서 값 하나 읽기. 주석 줄은 무시하고, 같은 키가 여러 번이면 마지막 값을 쓴다
# 앞뒤 공백과 감싼 따옴표('a' · "a")는 벗긴다. 비밀값은 이 함수로 읽어서 출력하지 않는다
env_value() {
  local v
  v="$(grep -E "^[[:space:]]*$1[[:space:]]*=" .env | tail -n1 | cut -d= -f2- || true)"
  v="${v#"${v%%[![:space:]]*}"}"
  v="${v%"${v##*[![:space:]]}"}"
  v="${v#[\"\']}"
  v="${v%[\"\']}"
  printf '%s' "$v"
}

log() { printf '\n==> %s\n' "$*"; }
fail() { printf '\n배포 중단: %s\n' "$*" >&2; exit 1; }

log "1/6 사전 확인"
[[ -f .env ]] || fail ".env가 없습니다. cp .env.example .env 후 값을 채워 주세요."
cert_dir="$(env_value CERT_DIR)"
cert_dir="${cert_dir:-/etc/wekey/certs}"
# 인증서 폴더는 root만 읽을 수 있어서(700) sudo로 확인한다. -s: 파일이 있고 비어 있지 않음
sudo test -s "$cert_dir/origin.pem" || fail "$cert_dir/origin.pem 이 없습니다."
sudo test -s "$cert_dir/origin.key" || fail "$cert_dir/origin.key 가 없습니다."

# 개인 키는 소유자만 읽을 수 있어야 한다 (그룹 · 다른 사용자 권한이 하나라도 있으면 중단)
key_mode="$(sudo stat -c '%a' "$cert_dir/origin.key")"
[[ "$key_mode" =~ ^[0-7]00$ ]] || fail "origin.key 권한이 $key_mode 입니다. sudo chmod 600 $cert_dir/origin.key 후 다시 실행해 주세요."

# ALLOWED_HOSTS의 첫 값을 서비스 도메인으로 보고 마지막 상태 확인에 쓴다
domain="$(env_value ALLOWED_HOSTS | cut -d, -f1 | tr -d '[:space:]')"
[[ -n "$domain" ]] || fail ".env의 ALLOWED_HOSTS가 비어 있습니다."
# 빌드 전에 compose 파일 · .env 값이 제대로 합쳐지는지 먼저 확인한다
compose config --quiet || fail "compose 설정 오류"

log "2/6 DB 백업"
mkdir -p backups
# 배포 중 migrate가 데이터를 바꾸므로, DB가 떠 있으면 배포 전에 먼저 덤프해 둔다
if [[ -n "$(compose ps -q postgres 2>/dev/null)" ]]; then
  file="backups/wekey-$(date +%Y%m%d-%H%M%S).sql.gz"
  # 컨테이너 안의 POSTGRES_USER · POSTGRES_DB를 그대로 쓴다
  compose exec -T postgres sh -c 'pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB"' | gzip > "$file"
  # 압축 파일이 깨지지 않았고 덤프 끝 표시까지 들어 있는지 확인한다 (디스크 부족 등으로 잘린 백업 방지)
  gzip -t "$file" || fail "백업 파일이 손상됐습니다: $file"
  # grep -q를 파이프 끝에 두면 pipefail에서 앞 명령이 SIGPIPE로 실패할 수 있어 입력으로 넘긴다
  grep -q "PostgreSQL database dump complete" < <(gzip -dc "$file" | tail -n 5) \
    || fail "백업이 끝까지 저장되지 않았습니다: $file"
  echo "백업: $file ($(du -h "$file" | cut -f1))"
  
  # 오래된 백업은 최근 BACKUP_KEEP개만 남긴다
  # shellcheck disable=SC2012  # 파일 이름은 이 스크립트가 만든 날짜 형식뿐이다
  ls -1t backups/wekey-*.sql.gz | tail -n +"$((BACKUP_KEEP + 1))" | xargs -r rm --
else
  echo "postgres가 아직 없어 건너뜀 (첫 배포)"
fi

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
# 2초 간격으로 최대 60초 기다린다. 관리자 로그인 화면이 200이면 nginx → backend → DB까지 살아 있다는 뜻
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

# 새 이미지로 바뀐 뒤 남은 옛 이미지 정리
docker image prune -f >/dev/null

printf '\n배포 완료: https://%s\n' "$domain"
