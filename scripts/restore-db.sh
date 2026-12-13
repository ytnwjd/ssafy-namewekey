#!/usr/bin/env bash
# DB 백업을 되살린다. 지금 DB는 지우지 않고 옆에 남겨 둔다.
#
#   bash scripts/restore-db.sh --list                          # 배포 기록과 백업 파일이 남아 있는지
#   bash scripts/restore-db.sh backups/wekey-<시각>-<커밋>.sql.gz
#   RESTORE_MIGRATE=1 bash scripts/restore-db.sh <파일>        # 지금 코드의 마이그레이션까지 적용해서 되살리기
#
# 순서
#   1. 파일 · 이름 검사
#   2. 별도 DB(<DB>_restore)에 넣기
#   3. 그 DB에서 검증: 덤프와 테이블별 행 수 · 확장 · 제약 조건 비교, 지금 코드와 마이그레이션이 맞는지
#   4. 전환: web · backend 멈춤 → 이름 바꾸기(<DB> → <DB>_before_<시각>, <DB>_restore → <DB>)
#   5. backend만 먼저 띄워 새 DB 확인 → 통과하면 web 시작 (그 전까지 사용자 요청은 들어오지 않는다)
#      확인이 실패하면 자동으로 원래 DB로 이름을 되돌리고 서비스를 다시 띄운다
#
# 종료 코드 (마지막 줄에 RESTORE_* 상태도 출력)
#   0  RESTORE_SUCCEEDED         새 DB로 서비스 중. 이전 DB는 <DB>_before_<시각>
#   1  RESTORE_ABORTED           전환 전에 멈춤. 서비스 DB는 그대로
#   2  RESTORE_REVERTED          전환 뒤 확인 실패 → 원래 DB로 되돌려 서비스 중 (새 데이터 쓰기 없었음)
#   3  RESTORE_REVERT_FAILED     되돌리기도 실패. web은 멈춘 상태 (사용자 쓰기 없음), 안내대로 직접 복구
#   4  RESTORE_WEB_FAILED        새 DB 확인은 통과, web만 시작 실패. DB는 새 DB

set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"
umask 077

# deploy.sh와 같은 운영 설정 · 같은 잠금을 쓴다 (배포와 복원이 겹치지 않게)
export COMPOSE_FILE="docker-compose.yml:docker-compose.prod.yml"
LOCK_FILE="${DEPLOY_LOCK:-/var/lib/wekey/deploy.lock}"
compose() { docker compose "$@"; }
log() { printf '\n==> %s\n' "$*"; }

# 전환 전 실패: 서비스 DB는 그대로
fail() {
  printf '\n복원 중단: %s\n' "$*" >&2
  echo "RESTORE_ABORTED (서비스 DB는 그대로입니다)" >&2
  exit 1
}

history="backups/deploy-history.tsv"

# 배포 기록의 start 줄(배포 전 커밋 · 배포 직전 백업)과 그 백업 파일이 아직 있는지 보여 준다
if [[ "${1:-}" == "--list" ]]; then
  [[ -f "$history" ]] || fail "$history 이 없습니다."
  printf '%-19s  %-7s  %-4s  %-8s  %s\n' "시각" "커밋" "파일" "결과" "배포 직전 백업"
  # 배포 ID(6번째 칸)로 start 줄과 결과 줄(ok · failed)을 잇는다. ID가 없는 예전 줄은 결과를 "-"로 둔다
  awk -F'\t' '
    NR == 1 { next }
    $2 == "start" { n++; at[n] = $1; sha[n] = $3; file[n] = $4; id[n] = $6 }
    ($2 == "ok" || $2 == "failed") && $6 != "" { result[$6] = $2 }
    END { for (i = 1; i <= n; i++) printf "%s\t%s\t%s\t%s\n", at[i], sha[i], file[i], (id[i] != "" && id[i] in result) ? result[id[i]] : "-" }
  ' "$history" | tail -n "${LIST_LIMIT:-10}" | while IFS=$'\t' read -r at sha file state; do
    if [[ "$file" == "-" ]]; then mark="-"; elif [[ -f "$file" ]]; then mark="있음"; else mark="없음"; fi
    printf '%-19s  %-7s  %-4s  %-8s  %s\n' "$at" "${sha:0:7}" "$mark" "$state" "$file"
  done
  exit 0
fi

file="${1:-}"
[[ -n "$file" ]] || fail "되살릴 백업 파일을 적어 주세요. 목록: bash scripts/restore-db.sh --list"
[[ -f "$file" ]] || fail "$file 이 없습니다. 오래된 백업은 정리됐을 수 있습니다 (내 컴퓨터에 받아 둔 사본을 backups/에 올려 다시 실행)."

[[ -f "$LOCK_FILE" ]] || fail "$LOCK_FILE 이 없습니다. sudo bash scripts/server-setup.sh 를 한 번 실행해 주세요."
exec 9>>"$LOCK_FILE"
flock -n 9 || fail "배포나 복원이 진행 중입니다. 끝난 뒤 다시 실행해 주세요."

log "1/5 파일 · 이름 검사"
gzip -t "$file" || fail "백업 파일이 손상됐습니다."
grep -q "PostgreSQL database dump complete" < <(gzip -dc "$file" | tail -n 5) \
  || fail "백업이 끝까지 저장되지 않은 파일입니다."
running="$(compose ps -q --status running postgres)" || fail "postgres 상태를 조회하지 못했습니다 (docker compose ps 실패)."
[[ -n "$running" ]] || fail "postgres 컨테이너가 떠 있지 않습니다."

# 컨테이너 안의 POSTGRES_USER로 psql을 실행한다. $1: 붙을 DB, 나머지: psql 옵션
# 컨테이너의 sh는 dash라 bash 문법 없이 shift로 넘긴다
pg() {
  compose exec -T postgres sh -c \
    'd="$1"; shift; psql -v ON_ERROR_STOP=1 -X -q -U "$POSTGRES_USER" -d "$d" "$@"' sh "$@"
}
# backend 이미지로 다른 DB에 붙어 manage.py를 실행한다 (지금 서비스 중인 backend는 건드리지 않음)
manage_on() {
  local target="$1"; shift
  compose run --rm --no-deps -T -e POSTGRES_DB="$target" backend python manage.py "$@"
}
db_exists() {
  [[ "$(pg postgres -At -c "select count(*) from pg_database where datname = '$1'")" == "1" ]]
}

db="$(compose exec -T postgres sh -c 'printf %s "$POSTGRES_DB"')"
[[ "$db" =~ ^[A-Za-z_][A-Za-z0-9_]*$ ]] || fail "DB 이름을 확인할 수 없습니다: $db"
stamp="$(date +%Y%m%d_%H%M%S)"
restore_db="${db}_restore"
before_db="${db}_before_${stamp}"
failed_db="${db}_failed_${stamp}"
# PostgreSQL은 63바이트보다 긴 이름을 잘라 쓴다. 잘리면 다른 DB(서비스 DB 포함)와 이름이 겹쳐
# DROP · RENAME이 엉뚱한 DB에 닿을 수 있으므로, 긴 이름은 아예 받지 않는다 (위 정규식으로 ASCII만)
for name in "$restore_db" "$before_db" "$failed_db"; do
  [[ ${#name} -le 63 ]] || fail "DB 이름이 63자를 넘습니다: $name (POSTGRES_DB를 더 짧게)"
done
# 보관용 이름이 이미 있으면 덮어쓰지 않고 멈춘다
db_exists "$before_db" && fail "$before_db 가 이미 있습니다. 잠시 뒤 다시 실행해 주세요."
db_exists "$failed_db" && fail "$failed_db 가 이미 있습니다. 잠시 뒤 다시 실행해 주세요."

# 넣기 · 검증 중에 실패하면 별도 DB를 지운다. 전환이 시작된 뒤에는 지우지 않는다
switched=0
counts_file="$(mktemp)"
cleanup() {
  rm -f -- "$counts_file"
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
gzip -dc "$file" | pg "$restore_db" --single-transaction >/dev/null || fail "넣기 실패."

log "3/5 검증"
# 덤프 파일에서 기대값을 뽑는다 (COPY 데이터 블록 밖의 줄만 본다)
#   T <테이블> <행 수> : COPY 블록의 줄 수 = 그 테이블의 행 수 (text 형식은 행 하나가 한 줄)
#   E <확장 이름>      : CREATE EXTENSION
#   C                  : 제약 조건 하나 (ALTER TABLE ... ADD CONSTRAINT = PK · UNIQUE · FK · EXCLUDE,
#                        CREATE TABLE 안의 CONSTRAINT ... CHECK)
gzip -dc "$file" | awk '
  inside && $0 == "\\." { print "T", table, rows; inside = 0; next }
  inside { rows++; next }
  /^COPY / { table = $2; rows = 0; inside = 1; next }
  /^CREATE EXTENSION / { name = ($3 == "IF") ? $6 : $3; gsub(/[";]/, "", name); print "E", name; next }
  /^[[:space:]]+ADD CONSTRAINT / || /^[[:space:]]+CONSTRAINT [^ ]+ CHECK / { print "C" }
' > "$counts_file" || fail "덤프 파일을 읽지 못했습니다."

tables="$(awk '$1 == "T" { print $2 }' "$counts_file")"
[[ -n "$tables" ]] || fail "덤프에 테이블 데이터가 없습니다."
# 핵심 테이블이 덤프에 들어 있는지 (빈 덤프 · 다른 DB 덤프 방지)
for table in public.django_migrations public.app_user; do
  grep -qxF "$table" <<<"$tables" || fail "덤프에 $table 이 없습니다."
done

# 1) 테이블별 행 수: 덤프의 COPY 줄 수와 되살린 DB의 count(*)가 모두 같아야 한다
query=""
while read -r table; do
  [[ "$table" =~ ^[a-z_][a-z0-9_]*\.[a-z_][a-z0-9_]*$ ]] || fail "예상하지 못한 테이블 이름: $table"
  query+="${query:+ union all }select '$table', count(*) from $table"
done <<<"$tables"
expected="$(awk '$1 == "T" { print $2, $3 }' "$counts_file" | sort)"
actual="$(pg "$restore_db" -At -F' ' -c "$query" | sort)" || fail "행 수 질의 실패."
if [[ "$expected" != "$actual" ]]; then
  diff <(echo "$expected") <(echo "$actual") >&2 || true
  fail "덤프와 되살린 DB의 행 수가 다릅니다 (위: 덤프 < > 되살린 DB)."
fi

# 2) 확장: 덤프가 만든 확장(예: vector)이 모두 있어야 한다
for ext in $(awk '$1 == "E" { print $2 }' "$counts_file"); do
  [[ "$(pg "$restore_db" -At -c "select count(*) from pg_extension where extname = '$ext'")" == "1" ]] \
    || fail "확장 $ext 이 없습니다."
done

# 3) 제약 조건 수: PK · UNIQUE · FK · EXCLUDE · CHECK (NOT NULL은 컬럼 속성이라 세지 않는다)
expected_constraints="$(grep -c '^C$' "$counts_file" || true)"
actual_constraints="$(pg "$restore_db" -At -c "select count(*) from pg_constraint c
  join pg_namespace n on n.oid = c.connamespace
  where n.nspname = 'public' and c.conrelid <> 0 and c.contype in ('p', 'u', 'f', 'x', 'c')")" \
  || fail "제약 조건 질의 실패."
[[ "$expected_constraints" == "$actual_constraints" ]] \
  || fail "제약 조건 수가 다릅니다 (덤프 $expected_constraints, 되살린 DB $actual_constraints)."

table_count="$(wc -l <<<"$tables" | tr -d ' ')"
total_rows="$(awk '$1 == "T" { s += $3 } END { print s + 0 }' "$counts_file")"
users="$(pg "$restore_db" -At -c "select count(*) from app_user")"
echo "되살린 DB: 테이블 ${table_count}개 행 수 일치 (총 ${total_rows}행), 확장 · 제약 조건 ${actual_constraints}개 일치, 사용자 ${users}명"

# 4) 지금 코드와 스키마가 맞는지 (전환 전에, 되살린 DB에 대고 확인한다)
#    코드가 백업보다 새 마이그레이션을 가지면 실패한다. 롤백이면 코드를 먼저 그 배포 전 커밋으로 돌리고,
#    데이터만 되살리고 코드는 유지할 거면 RESTORE_MIGRATE=1로 되살린 DB에 마이그레이션을 적용한다
if ! manage_on "$restore_db" migrate --check >/dev/null; then
  if [[ "${RESTORE_MIGRATE:-}" == "1" ]]; then
    echo "되살린 DB에 지금 코드의 마이그레이션을 적용합니다 (RESTORE_MIGRATE=1)"
    manage_on "$restore_db" migrate --noinput || fail "마이그레이션 적용 실패."
    manage_on "$restore_db" migrate --check >/dev/null || fail "마이그레이션 적용 뒤에도 확인 실패."
  else
    fail "지금 코드에 백업보다 새 마이그레이션이 있습니다. 롤백이면 코드를 그 배포 전 커밋으로 먼저 돌리고(docs/deploy.md 롤백), 코드는 유지하려면 RESTORE_MIGRATE=1 로 다시 실행해 주세요."
  fi
fi
echo "지금 코드와 스키마가 맞습니다 (migrate --check 통과)"

if [[ "${RESTORE_YES:-}" != "1" ]]; then
  # 위의 docker compose exec가 표준 입력을 읽을 수 있어 답은 터미널(/dev/tty)에서 직접 받는다
  answer=""
  read -r -p "이 DB로 바꿀까요? 서비스가 잠깐 멈춥니다. (yes 입력) " answer </dev/tty || true
  [[ "$answer" == "yes" ]] || fail "취소했습니다."
fi

# 지금 DB에 남은 연결을 끊는다 (이름을 바꾸려면 연결이 없어야 한다)
terminate() {
  pg postgres -c "select pg_terminate_backend(pid) from pg_stat_activity
    where datname in ('$1', '$2') and pid <> pg_backend_pid()" >/dev/null || true
}
# 두 이름 바꾸기를 한 트랜잭션으로: 둘 다 되거나 둘 다 안 된다
swap() {
  pg postgres --single-transaction \
    -c "ALTER DATABASE \"$1\" RENAME TO \"$2\"" \
    -c "ALTER DATABASE \"$3\" RENAME TO \"$4\"" >/dev/null
}
db_check() {
  compose exec -T backend python manage.py shell -c \
    "from django.db import connection; connection.cursor().execute('SELECT 1')" \
    && compose exec -T backend python manage.py migrate --check >/dev/null
}
# backend가 떠서 응답할 때까지 최대 60초 기다린다
wait_backend() {
  local _
  for _ in $(seq 1 30); do
    [[ -n "$(compose ps -q --status running backend 2>/dev/null)" ]] && db_check 2>/dev/null && return 0
    sleep 2
  done
  return 1
}

log "4/5 전환 ($db → $before_db, $restore_db → $db)"
# web을 먼저 멈춰 새 요청(쓰기)을 막는다
compose stop web backend
terminate "$db" "$restore_db"
if ! swap "$db" "$before_db" "$restore_db" "$db"; then
  # 이름은 하나도 안 바뀌었으니 원래 DB로 서비스를 다시 띄운다
  compose start backend web || true
  fail "DB 이름 바꾸기 실패. 서비스는 원래 DB($db)로 다시 시작했습니다."
fi
switched=1

log "5/5 새 DB 확인 (web은 아직 멈춘 상태)"
compose start backend || true
if ! wait_backend; then
  compose logs --tail=50 backend >&2 || true
  echo "새 DB 확인 실패. 원래 DB로 되돌립니다 (web을 열지 않아 새 DB에 사용자 쓰기는 없었습니다)." >&2
  compose stop backend || true
  terminate "$db" "$before_db"
  if swap "$db" "$failed_db" "$before_db" "$db" && compose start backend web; then
    printf '\n되살린 DB는 %s 로 남겨 두었습니다. 원인을 확인한 뒤 지웁니다.\n' "$failed_db" >&2
    echo "RESTORE_REVERTED (원래 DB로 서비스 중)" >&2
    exit 2
  fi
  cat >&2 <<EOF

되돌리기도 실패했습니다. web은 멈춰 있어 사용자 쓰기는 없습니다. 지금 DB 상태:
  - $db         : 되살린 DB (확인 실패), 또는 이름이 이미 바뀌었다면 원래 DB
  - $before_db  : 원래 서비스 DB (되돌리기 전이라면 이 이름)
아래로 DB 목록을 확인하고 docs/deploy.md의 "되살리기 취소"를 따라 원래 DB를 $db 로 되돌린 뒤
docker compose start backend web 으로 띄웁니다:
  docker compose exec -T postgres sh -c 'psql -U "\$POSTGRES_USER" -d postgres -l'
EOF
  echo "RESTORE_REVERT_FAILED" >&2
  exit 3
fi

if ! compose start web; then
  echo "새 DB 확인은 통과했지만 web 시작에 실패했습니다. DB는 되살린 DB($db)이고, 원래 DB는 $before_db 입니다." >&2
  echo "docker compose logs web 으로 원인을 확인한 뒤 docker compose start web 으로 띄웁니다." >&2
  echo "RESTORE_WEB_FAILED" >&2
  exit 4
fi

printf '\n복원 완료. 이전 DB는 %s 로 남겨 두었습니다. 확인이 끝나면 docs/deploy.md에 따라 지웁니다.\n' "$before_db"
echo "주의: 지금부터 새 DB에 사용자 데이터가 쌓입니다. 이전 DB로 되돌리려면 먼저 지금 DB를 백업합니다 (docs/deploy.md)."
echo "RESTORE_SUCCEEDED"
