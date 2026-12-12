#!/usr/bin/env bash
# DB 백업을 되살린다. 지금 DB는 지우지 않고 옆에 남겨 둔다.
#
#   bash scripts/restore-db.sh --list                          # 배포 기록과 백업 파일이 남아 있는지
#   bash scripts/restore-db.sh backups/wekey-<시각>-<커밋>.sql.gz
#
# 순서: 파일 검사 → 별도 DB(<DB>_restore)에 넣기 → 그 DB에서 검증 → web · backend 멈춤
#       → 이름 바꾸기(<DB> → <DB>_before_<시각>, <DB>_restore → <DB>) → backend · web 시작 → DB 질의 확인
# 넣기 · 검증이 실패하면 별도 DB만 지우고 멈춘다. 이때 서비스는 멈추지 않고 지금 DB를 계속 쓴다.

set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"
umask 077

# deploy.sh와 같은 운영 설정 · 같은 잠금을 쓴다 (배포와 복원이 겹치지 않게)
export COMPOSE_FILE="docker-compose.yml:docker-compose.prod.yml"
LOCK_FILE="${DEPLOY_LOCK:-/var/lib/wekey/deploy.lock}"
compose() { docker compose "$@"; }
log() { printf '\n==> %s\n' "$*"; }
fail() { printf '\n복원 중단: %s\n' "$*" >&2; exit 1; }

history="backups/deploy-history.tsv"

# 배포 기록의 start 줄(배포 전 커밋 · 배포 직전 백업)과 그 백업 파일이 아직 있는지 보여 준다
# 백업은 최근 BACKUP_KEEP개만 남으므로, "없음"인 배포는 서버 백업으로 되돌릴 수 없다
if [[ "${1:-}" == "--list" ]]; then
  [[ -f "$history" ]] || fail "$history 이 없습니다."
  printf '%-19s  %-7s  %-4s  %s\n' "시각" "커밋" "파일" "배포 직전 백업"
  while IFS=$'\t' read -r at state sha file _; do
    [[ "$state" == "start" ]] || continue
    if [[ "$file" == "-" ]]; then mark="-"; elif [[ -f "$file" ]]; then mark="있음"; else mark="없음"; fi
    printf '%-19s  %-7s  %-4s  %s\n' "$at" "${sha:0:7}" "$mark" "$file"
  done < "$history" | tail -n "${LIST_LIMIT:-10}"
  exit 0
fi

file="${1:-}"
[[ -n "$file" ]] || fail "되살릴 백업 파일을 적어 주세요. 목록: bash scripts/restore-db.sh --list"
[[ -f "$file" ]] || fail "$file 이 없습니다. 최근 BACKUP_KEEP개만 남으므로 지워졌을 수 있습니다 (내 컴퓨터에 받아 둔 사본을 backups/에 올려 다시 실행)."

[[ -f "$LOCK_FILE" ]] || fail "$LOCK_FILE 이 없습니다. sudo bash scripts/server-setup.sh 를 한 번 실행해 주세요."
exec 9>>"$LOCK_FILE"
flock -n 9 || fail "배포나 복원이 진행 중입니다. 끝난 뒤 다시 실행해 주세요."

log "1/5 파일 검사"
gzip -t "$file" || fail "백업 파일이 손상됐습니다."
grep -q "PostgreSQL database dump complete" < <(gzip -dc "$file" | tail -n 5) \
  || fail "백업이 끝까지 저장되지 않은 파일입니다."
[[ -n "$(compose ps -q postgres 2>/dev/null)" ]] || fail "postgres 컨테이너가 떠 있지 않습니다."

# 컨테이너 안의 POSTGRES_USER로 psql을 실행한다. $1: 붙을 DB, 나머지: psql 옵션
# 컨테이너의 sh는 dash라 bash 문법 없이 shift로 넘긴다
pg() {
  compose exec -T postgres sh -c \
    'd="$1"; shift; psql -v ON_ERROR_STOP=1 -X -q -U "$POSTGRES_USER" -d "$d" "$@"' sh "$@"
}
db="$(compose exec -T postgres sh -c 'printf %s "$POSTGRES_DB"')"
[[ "$db" =~ ^[A-Za-z_][A-Za-z0-9_]*$ ]] || fail "DB 이름을 확인할 수 없습니다: $db"
restore_db="${db}_restore"
before_db="${db}_before_$(date +%Y%m%d_%H%M%S)"

# 넣기 · 검증 중에 실패하면 별도 DB를 지운다. 전환이 끝난 뒤에는 지우지 않는다
switched=0
cleanup() {
  if [[ $switched -eq 0 ]]; then
    pg postgres -c "DROP DATABASE IF EXISTS \"$restore_db\"" >/dev/null 2>&1 || true
  fi
}
trap cleanup EXIT

log "2/5 별도 DB($restore_db)에 넣기"
# 예전에 실패하고 남은 별도 DB가 있으면 지우고 빈 DB로 새로 만든다 (서비스 DB는 건드리지 않음)
pg postgres -c "DROP DATABASE IF EXISTS \"$restore_db\"" -c "CREATE DATABASE \"$restore_db\""
# 오류가 하나라도 나면 멈추고(ON_ERROR_STOP) 전체를 되돌린다(--single-transaction)
# pipefail이라 gunzip · psql 어느 쪽이 실패해도 여기서 멈춘다
gzip -dc "$file" | pg "$restore_db" --single-transaction >/dev/null \
  || fail "넣기 실패. 서비스 DB($db)는 그대로입니다."

log "3/5 검증"
# 테이블이 실제로 들어왔는지 본다. 마이그레이션 기록이 비어 있으면 빈 덤프로 본다
counts="$(pg "$restore_db" -At -F' ' \
  -c "select (select count(*) from django_migrations), (select count(*) from app_user)")" \
  || fail "검증 질의 실패. 서비스 DB($db)는 그대로입니다."
read -r migrations users <<<"$counts"
[[ "$migrations" -gt 0 ]] || fail "마이그레이션 기록이 비어 있습니다. 서비스 DB($db)는 그대로입니다."
echo "되살린 DB: 마이그레이션 기록 ${migrations}개, 사용자 ${users}명"

if [[ "${RESTORE_YES:-}" != "1" ]]; then
  # 위의 docker compose exec가 표준 입력을 읽을 수 있어 답은 터미널(/dev/tty)에서 직접 받는다
  answer=""
  read -r -p "이 DB로 바꿀까요? 서비스가 잠깐 멈춥니다. (yes 입력) " answer </dev/tty || true
  [[ "$answer" == "yes" ]] || fail "취소했습니다. 서비스 DB($db)는 그대로입니다."
fi

log "4/5 전환 ($db → $before_db, $restore_db → $db)"
compose stop web backend
# 남은 연결(psql 창 등)을 끊어야 이름을 바꿀 수 있다
pg postgres -c "select pg_terminate_backend(pid) from pg_stat_activity
  where datname in ('$db', '$restore_db') and pid <> pg_backend_pid()" >/dev/null || true
# 두 이름 바꾸기는 한 트랜잭션이라 둘 다 되거나 둘 다 안 된다
if ! pg postgres --single-transaction \
  -c "ALTER DATABASE \"$db\" RENAME TO \"$before_db\"" \
  -c "ALTER DATABASE \"$restore_db\" RENAME TO \"$db\"" >/dev/null; then
  # 이름은 하나도 안 바뀌었으니 원래 DB로 서비스를 다시 띄운다
  compose start backend web
  fail "DB 이름 바꾸기 실패. 서비스는 원래 DB($db)로 다시 시작했습니다."
fi
switched=1

log "5/5 시작 · 확인"
compose start backend web
compose exec -T backend python manage.py shell -c \
  "from django.db import connection; connection.cursor().execute('SELECT 1')" \
  || fail "DB 질의 실패. 되돌리려면 docs/deploy.md의 '되살리기 취소'를 봐 주세요 (이전 DB: $before_db)."
# 롤백 중이면 지금 코드가 백업보다 새 마이그레이션을 가질 수 있다. 실패로 막지 않고 알려만 준다
if ! compose exec -T backend python manage.py migrate --check >/dev/null; then
  echo "주의: 지금 코드에 적용 안 된 마이그레이션이 있습니다. 롤백 중이면 코드도 그 배포 전 커밋으로 돌려 주세요."
fi

printf '\n복원 완료. 이전 DB는 %s 로 남겨 두었습니다. 확인이 끝나면 docs/deploy.md에 따라 지웁니다.\n' "$before_db"
