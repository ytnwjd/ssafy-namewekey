#!/usr/bin/env bash
# DB 백업을 되살리거나, 되살리기 전 DB로 되돌린다. 지금 DB는 지우지 않고 옆에 남겨 둔다.
#
#   bash scripts/restore-db.sh --list                          # 배포 기록과 백업 파일이 남아 있는지
#   bash scripts/restore-db.sh backups/wekey-<시각>-<커밋>.sql.gz
#   RESTORE_MIGRATE=1 bash scripts/restore-db.sh <파일>        # 지금 코드의 마이그레이션까지 적용해서 되살리기
#   bash scripts/restore-db.sh --undo <DB>_before_<시각>        # 되살리기 취소: 남겨 둔 이전 DB로 되돌리기
#   bash scripts/restore-db.sh --check                         # 서비스 확인만 (직접 복구한 뒤)
#
# 되살리기 순서
#   1. 사전 확인: 파일 검사, 코드(git HEAD)와 backend 이미지의 커밋이 같은지(다르면 HEAD로 다시 빌드), 쓸 DB 이름
#   2. 이번 작업만의 별도 DB(<DB>_restore_<시각>)를 새로 만들어 넣기
#   3. 그 DB에서 검증: 덤프와 테이블별 행 수 · 확장 · 제약 조건 비교, HEAD 이미지로 마이그레이션이 맞는지
#   4. 전환: web · backend 멈춤 → 이름 바꾸기(<DB> → <DB>_before_<시각>, 별도 DB → <DB>)
#   5. backend만 먼저 띄워 새 DB 확인 → 통과하면 web 시작 → HTTP 확인 (그 전까지 사용자 요청은 들어오지 않는다)
#      backend 확인이 실패하면 자동으로 원래 DB · 원래 이미지로 되돌리고, 되돌린 서비스도 똑같이 확인한다
#
# 되살리기 취소(--undo)는 1 · 3(마이그레이션) 확인 뒤 지금 DB를 백업하고, 4 · 5를 같은 방식으로 한다
#
# 종료 코드 (마지막 줄에 RESTORE_* 상태도 출력)
#   0  RESTORE_SUCCEEDED         새 DB로 서비스 중 (backend · HTTP 확인 통과). 이전 DB는 남겨 둔 이름으로
#   1  RESTORE_ABORTED           전환 전에 멈춤. 서비스 DB · 이미지는 그대로
#   2  RESTORE_REVERTED          전환 뒤 확인 실패 → 원래 DB · 이미지로 되돌렸고, 되돌린 서비스 확인도 통과
#   3  RESTORE_REVERT_FAILED     되돌리기나 되돌린 뒤 확인이 실패. web은 멈춘 상태 (사용자 쓰기 없음), 안내대로 직접 복구
#   4  RESTORE_WEB_FAILED        새 DB · backend 확인은 통과, web 시작이나 HTTP 확인만 실패. DB는 새 DB, web은 멈춤

set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"
umask 077

# 전환 전 실패: 서비스 DB는 그대로
fail() {
  printf '\n복원 중단: %s\n' "$*" >&2
  echo "RESTORE_ABORTED (서비스 DB는 그대로입니다)" >&2
  exit 1
}

# shellcheck source=lib/common.sh
source "$ROOT/scripts/lib/common.sh"

history="backups/deploy-history.tsv"

# 배포 기록의 start 줄(롤백 기준 커밋 · 배포 직전 백업)과 그 백업 파일이 아직 있는지 보여 준다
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

# 서비스 확인만 한다 (직접 복구한 뒤 등). 잠금을 잡고 backend DB · HTTP · Redis 채널 레이어를 본다
#   0  SERVICE_OK      1  SERVICE_FAILED
if [[ "${1:-}" == "--check" ]]; then
  take_lock
  load_config
  domain="$(service_domain)"
  # Redis 확인 출력은 성공하면 버리고, 실패하면 원인을 보여 준다
  if wait_backend_db && check_http && { layer_out="$(check_channel_layer 2>&1)" \
      || { printf 'Redis 채널 레이어 확인 실패:\n%s\n' "$layer_out" >&2; false; }; }; then
    echo "SERVICE_OK (backend DB · migrate --check · HTTP · Redis 확인 통과)"
    exit 0
  fi
  compose ps >&2 || true
  echo "SERVICE_FAILED (docker compose logs backend web 으로 원인을 확인해 주세요)" >&2
  exit 1
fi

mode="restore"
file=""
undo_db=""
if [[ "${1:-}" == "--undo" ]]; then
  mode="undo"
  undo_db="${2:-}"
  [[ -n "$undo_db" ]] || fail "되돌아갈 DB 이름을 적어 주세요. 예: bash scripts/restore-db.sh --undo wekey_before_20261214_101500"
else
  file="${1:-}"
  [[ -n "$file" ]] || fail "되살릴 백업 파일을 적어 주세요. 목록: bash scripts/restore-db.sh --list"
  [[ -f "$file" ]] || fail "$file 이 없습니다. 오래된 백업은 정리됐을 수 있습니다 (내 컴퓨터에 받아 둔 사본을 backups/에 올려 다시 실행)."
fi

take_lock

log "1/5 사전 확인"
if [[ "$mode" == "restore" ]]; then
  gzip -t "$file" || fail "백업 파일이 손상됐습니다."
  grep -q "PostgreSQL database dump complete" < <(gzip -dc "$file" | tail -n 5) \
    || fail "백업이 끝까지 저장되지 않은 파일입니다."
fi
command -v python3 >/dev/null || fail "python3가 없습니다. sudo apt-get install -y python3"
docker info >/dev/null 2>&1 || fail "Docker에 연결할 수 없습니다 (docker info 실패)."
require_clean_tree
load_config
domain="$(service_domain)"
backend_image="$(config_value image backend)"
[[ -n "$backend_image" ]] || fail "backend 이미지 이름을 읽지 못했습니다."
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
# 0: 있음, 1: 없음, 2: 조회 실패 (조회가 실패했는데 "없음"으로 보고 진행하지 않게 나눈다)
db_exists() {
  local out
  out="$(pg postgres -At -c "select count(*) from pg_database where datname = '$1'")" || return 2
  case "$out" in
    1) return 0 ;;
    0) return 1 ;;
    *) return 2 ;;
  esac
}
# 쓸 이름이 비어 있는지 확인한다. 이미 있으면 남겨 둔 DB일 수 있어 지우지 않고 멈춘다
require_absent() {
  local rc=0
  db_exists "$1" || rc=$?
  case $rc in
    0) fail "$1 가 이미 있습니다. 이전 작업이 남긴 DB일 수 있어 건드리지 않습니다. 잠시 뒤 다시 실행해 주세요." ;;
    1) ;;
    *) fail "$1 가 있는지 조회하지 못했습니다 (psql 실패)." ;;
  esac
}

db="$(compose exec -T postgres sh -c 'printf %s "$POSTGRES_DB"')" || fail "DB 이름을 읽지 못했습니다."
[[ "$db" =~ ^[A-Za-z_][A-Za-z0-9_]*$ ]] || fail "DB 이름을 확인할 수 없습니다: $db"
stamp="$(date +%Y%m%d_%H%M%S)"
restore_db="${db}_restore_${stamp}"   # 이번 작업만 쓰는 별도 DB
before_db="${db}_before_${stamp}"     # 되살리기: 지금 서비스 DB를 남겨 둘 이름
undone_db="${db}_undone_${stamp}"     # 되살리기 취소: 지금 서비스 DB를 남겨 둘 이름
failed_db="${db}_failed_${stamp}"     # 전환 뒤 확인 실패: 들어온 DB를 남겨 둘 이름
# PostgreSQL은 63바이트보다 긴 이름을 잘라 쓴다. 잘리면 다른 DB(서비스 DB 포함)와 이름이 겹쳐
# DROP · RENAME이 엉뚱한 DB에 닿을 수 있으므로, 긴 이름은 아예 받지 않는다 (위 정규식으로 ASCII만)
for name in "$restore_db" "$before_db" "$undone_db" "$failed_db"; do
  [[ ${#name} -le 63 ]] || fail "DB 이름이 63자를 넘습니다: $name (POSTGRES_DB를 더 짧게)"
  require_absent "$name"
done

if [[ "$mode" == "undo" ]]; then
  [[ "$undo_db" =~ ^${db}_before_[0-9]{8}_[0-9]{6}$ ]] \
    || fail "되돌아갈 DB는 ${db}_before_<시각> 형식이어야 합니다: $undo_db"
  rc=0; db_exists "$undo_db" || rc=$?
  case $rc in
    0) ;;
    1) fail "$undo_db 가 없습니다. 목록: docker compose exec -T postgres sh -c 'psql -U \"\$POSTGRES_USER\" -d postgres -l'" ;;
    *) fail "$undo_db 가 있는지 조회하지 못했습니다 (psql 실패)." ;;
  esac
fi

# 검증 · 실행에 쓸 backend 이미지가 지금 코드(HEAD)로 빌드된 것인지 확인한다
# 롤백으로 코드를 이전 커밋으로 돌려도 이미지는 그대로라, 다르면 HEAD로 다시 빌드한다
head="$(git rev-parse HEAD)"
prev_image="$(running_backend_image)" || fail "backend 컨테이너를 조회하지 못했습니다."
built=0
image_sha="$(image_commit "$backend_image" || true)"
if [[ "$image_sha" != "$head" ]]; then
  echo "backend 이미지 커밋(${image_sha:-없음})이 지금 코드(${head:0:7})와 달라 이 커밋으로 다시 빌드합니다."
  echo "지금 떠 있는 backend 컨테이너는 전환 전까지 그대로 서비스합니다."
  built=1
  GIT_SHA="$head" compose build backend || fail "backend 이미지 빌드 실패."
  image_sha="$(image_commit "$backend_image" || true)"
  [[ "$image_sha" == "$head" ]] || fail "다시 빌드한 이미지의 커밋 라벨(${image_sha:-없음})이 ${head:0:7}와 다릅니다."
fi
echo "검증 · 실행 이미지: $backend_image (커밋 ${head:0:7})"

# 빌드 전 이미지로 이름표를 되돌린다 (전환 전에 멈추거나, 전환 뒤 원래 DB로 되돌릴 때)
# 떠 있던 컨테이너가 없었으면 되돌릴 이미지가 없다
restore_prev_tag() {
  [[ $built -eq 1 && -n "$prev_image" ]] || return 0
  docker tag "$prev_image" "$backend_image"
}

# 넣기 · 검증 중에 실패하면 이번 작업이 만든 별도 DB만 지운다. 전환이 시작된 뒤에는 지우지 않는다
switched=0
created=0
counts_file="$(mktemp)"
cleanup() {
  rm -f -- "$counts_file" backups/.wekey-*.sql.gz.partial 2>/dev/null || true
  if [[ $switched -eq 0 ]]; then
    if [[ $created -eq 1 ]]; then
      pg postgres -c "DROP DATABASE IF EXISTS \"$restore_db\"" >/dev/null 2>&1 \
        || echo "경고: 별도 DB $restore_db 를 지우지 못했습니다. 확인 뒤 직접 지워 주세요." >&2
    fi
    restore_prev_tag || echo "경고: backend 이미지 이름표를 되돌리지 못했습니다 (docker tag $prev_image $backend_image)." >&2
  fi
}
trap cleanup EXIT

if [[ "$mode" == "restore" ]]; then
  log "2/5 별도 DB($restore_db)에 넣기"
  # 위에서 이름이 비어 있는 것을 확인했고, CREATE DATABASE는 이름이 있으면 실패한다 (기존 DB를 지우지 않는다)
  pg postgres -c "CREATE DATABASE \"$restore_db\"" || fail "별도 DB를 만들지 못했습니다."
  created=1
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

  # 4) HEAD 이미지와 스키마가 맞는지 (전환 전에, 되살린 DB에 대고 확인한다)
  #    코드가 백업보다 새 마이그레이션을 가지면 실패한다. 롤백이면 코드를 먼저 그 배포 전 커밋으로 돌리고,
  #    데이터만 되살리고 코드는 유지할 거면 RESTORE_MIGRATE=1로 되살린 DB에 마이그레이션을 적용한다
  if ! manage_on "$restore_db" migrate --check >/dev/null; then
    if [[ "${RESTORE_MIGRATE:-}" == "1" ]]; then
      echo "되살린 DB에 커밋 ${head:0:7}의 마이그레이션을 적용합니다 (RESTORE_MIGRATE=1)"
      manage_on "$restore_db" migrate --noinput || fail "마이그레이션 적용 실패."
      manage_on "$restore_db" migrate --check >/dev/null || fail "마이그레이션 적용 뒤에도 확인 실패."
    else
      fail "지금 코드에 백업보다 새 마이그레이션이 있습니다. 롤백이면 코드를 그 배포 전 커밋으로 먼저 돌리고(docs/deploy.md 롤백), 코드는 유지하려면 RESTORE_MIGRATE=1 로 다시 실행해 주세요."
    fi
  fi
  echo "커밋 ${head:0:7}와 스키마가 맞습니다 (migrate --check 통과)"
  incoming="$restore_db"
  keep_as="$before_db"
  question="이 DB로 바꿀까요? 서비스가 잠깐 멈춥니다."
else
  log "2/5 지금 DB 백업 (되살리기 취소 전)"
  undo_backup="backups/before-undo-${stamp}.sql.gz"
  backup_db "$undo_backup" || fail "지금 DB를 백업하지 못했습니다. 백업 없이 되돌리지 않습니다."

  log "3/5 검증 ($undo_db)"
  manage_on "$undo_db" migrate --check >/dev/null \
    || fail "$undo_db 와 지금 코드(${head:0:7})의 마이그레이션이 맞지 않습니다. 그 DB를 쓰던 커밋으로 코드를 먼저 돌려 주세요."
  users="$(pg "$undo_db" -At -c "select count(*) from app_user")" || fail "$undo_db 질의 실패."
  echo "$undo_db: 사용자 ${users}명, 커밋 ${head:0:7}와 스키마가 맞습니다 (migrate --check 통과)"
  echo "지금 DB는 $undone_db 로 남기고, 백업은 $undo_backup 에 있습니다."
  incoming="$undo_db"
  keep_as="$undone_db"
  question="$undo_db 로 되돌릴까요? 서비스가 잠깐 멈춥니다. 지금 DB에 쌓인 데이터는 $undone_db 에만 남습니다."
fi

if [[ "${RESTORE_YES:-}" != "1" ]]; then
  # 위의 docker compose exec가 표준 입력을 읽을 수 있어 답은 터미널(/dev/tty)에서 직접 받는다
  answer=""
  read -r -p "$question (yes 입력) " answer </dev/tty || true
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
# 떠 있는 backend 컨테이너의 이미지 커밋이 기대한 커밋인지
backend_runs() {
  local id sha
  id="$(running_backend_image)" && [[ -n "$id" ]] || return 1
  sha="$(image_commit "$id" || true)"
  [[ "$sha" == "$1" ]]
}
# 떠 있는 backend 컨테이너가 지금 이미지 이름표가 가리키는 이미지(ID)로 실행 중인지
# 커밋 라벨만 보면 라벨 없는 이미지끼리는 구별이 안 돼서, 되돌리기에서는 이미지 ID를 비교한다
backend_runs_tag() {
  local want got
  want="$(docker image inspect -f '{{.Id}}' "$backend_image" 2>/dev/null)" && [[ -n "$want" ]] || return 1
  got="$(running_backend_image)" && [[ "$got" == "$want" ]]
}
# backend를 지금 이미지 이름표로 다시 띄운다. 이미지가 바뀌었으면 컨테이너를 새로 만든다
# --no-deps: backend-init(migrate)을 돌리지 않는다
up_backend() { compose up -d --no-deps backend; }
# web만 띄운다. compose start web은 의존 관계를 따라 backend-init까지 실행해서, 옛 이미지로 남은
# backend-init 컨테이너가 방금 넣은 DB에 다른 버전의 migrate를 적용할 수 있다 (--no-deps로 막는다)
up_web() { compose up -d --no-deps web; }

# 원래 DB · 원래 이미지로 서비스를 다시 띄우고 확인한다 (원래 DB가 이미 <DB> 이름일 때)
# backend 실행 · 원래 이미지로 떴는지 · DB · HTTP를 모두 확인해서 통과하면 0. 실패하면 web을 멈춰 사용자 쓰기를 막고 1
bring_back_original() {
  restore_prev_tag || { echo "backend 이미지 이름표를 되돌리지 못했습니다." >&2; compose stop web || true; return 1; }
  if ! up_backend; then
    compose logs --tail=50 backend >&2 || true
    echo "원래 이미지로 backend를 띄우지 못했습니다 (docker compose up 실패)." >&2
    compose stop web || true
    return 1
  fi
  if ! wait_backend_db || ! backend_runs_tag; then
    compose logs --tail=50 backend >&2 || true
    echo "원래 DB · 원래 이미지로 backend 확인(실행 이미지 · SELECT 1 · migrate --check)이 실패했습니다." >&2
    compose stop web || true
    return 1
  fi
  if ! up_web || ! check_http; then
    compose logs --tail=50 web backend >&2 || true
    echo "원래 DB로 backend는 떴지만 web · HTTP 확인이 실패했습니다." >&2
    compose stop web || true
    return 1
  fi
}

revert_failed() {
  cat >&2 <<EOF

$1
web은 멈춰 있어 사용자 쓰기는 없습니다. 지금 DB 이름:
$2
아래로 DB 목록을 확인하고 docs/deploy.md의 "되돌리기가 실패했을 때"를 따릅니다:
  docker compose exec -T postgres sh -c 'psql -U "\$POSTGRES_USER" -d postgres -l'
EOF
  echo "RESTORE_REVERT_FAILED" >&2
  exit 3
}

log "4/5 전환 ($db → $keep_as, $incoming → $db)"
# web을 먼저 멈춰 새 요청(쓰기)을 막는다
compose stop web backend
terminate "$db" "$incoming"
if ! swap "$db" "$keep_as" "$incoming" "$db"; then
  # 이름은 하나도 안 바뀌었으니 원래 DB · 원래 이미지로 서비스를 다시 띄워 확인한다
  echo "DB 이름 바꾸기에 실패했습니다. 원래 DB($db)로 서비스를 다시 띄웁니다." >&2
  switched=1   # 이미지 이름표는 bring_back_original이 되돌린다 (cleanup이 한 번 더 하지 않게)
  if bring_back_original; then
    printf '\n복원 중단: DB 이름 바꾸기 실패. 원래 DB(%s)로 서비스 중이고 HTTP 확인도 통과했습니다.\n' "$db" >&2
    [[ $created -eq 1 ]] && pg postgres -c "DROP DATABASE IF EXISTS \"$restore_db\"" >/dev/null 2>&1 || true
    echo "RESTORE_ABORTED (서비스 DB는 그대로입니다)" >&2
    exit 1
  fi
  revert_failed "DB 이름 바꾸기에 실패했고, 원래 DB로 다시 띄운 서비스도 확인을 통과하지 못했습니다." \
    "  - $db : 원래 서비스 DB (이름은 바뀌지 않았습니다)"
fi
switched=1

log "5/5 새 DB 확인 (web은 아직 멈춘 상태)"
# 띄우기 실패도 아래 확인 실패와 같이 원래 DB로 되돌린다
if ! up_backend || ! wait_backend_db || ! backend_runs "$head"; then
  compose logs --tail=50 backend >&2 || true
  echo "새 DB 확인 실패. 원래 DB로 되돌립니다 (web을 열지 않아 새 DB에 사용자 쓰기는 없었습니다)." >&2
  compose stop backend || true
  terminate "$db" "$keep_as"
  if ! swap "$db" "$failed_db" "$keep_as" "$db"; then
    revert_failed "원래 DB로 이름을 되돌리지 못했습니다." \
"  - $db : 들어온 DB (확인 실패)
  - $keep_as : 원래 서비스 DB"
  fi
  if ! bring_back_original; then
    revert_failed "DB 이름은 원래대로 되돌렸지만 원래 DB로 띄운 서비스가 확인을 통과하지 못했습니다." \
"  - $db : 원래 서비스 DB (되돌림 완료)
  - $failed_db : 들어온 DB (확인 실패)"
  fi
  printf '\n들어온 DB는 %s 로 남겨 두었습니다. 원인을 확인한 뒤 지웁니다.\n' "$failed_db" >&2
  if [[ $built -eq 1 ]]; then
    echo "backend는 원래 이미지로 서비스 중입니다. 지금 코드(HEAD ${head:0:7})와 다르니, 코드를 원래 커밋으로 돌려 두세요." >&2
  fi
  echo "RESTORE_REVERTED (원래 DB로 서비스 중, HTTP 확인 통과)" >&2
  exit 2
fi

if ! up_web || ! check_http; then
  compose logs --tail=50 web backend >&2 || true
  # HTTP로 확인되지 않은 상태에서 사용자 요청이 새 DB에 들어오지 않게 web을 멈춘다
  compose stop web >&2 || echo "경고: web을 멈추지 못했습니다. docker compose stop web 을 직접 실행해 주세요." >&2
  cat >&2 <<EOF
새 DB · backend 확인은 통과했지만 web 시작이나 HTTP 확인이 실패해 web을 멈췄습니다 (사용자 접속 없음).
  - $db : 들어온 DB (backend 확인 통과)
  - $keep_as : 이전 서비스 DB
web 로그로 원인을 확인한 뒤 docker compose up -d --no-deps web 으로 띄우고 바로 bash scripts/restore-db.sh --check 로 확인합니다.
--check가 실패하면 docker compose stop web 으로 다시 막습니다.
EOF
  echo "RESTORE_WEB_FAILED" >&2
  exit 4
fi

if [[ "$mode" == "restore" ]]; then
  printf '\n복원 완료 (backend · HTTP 확인 통과). 이전 DB는 %s 로 남겨 두었습니다. 확인이 끝나면 docs/deploy.md에 따라 지웁니다.\n' "$keep_as"
  echo "주의: 지금부터 새 DB에 사용자 데이터가 쌓입니다. 이전 DB로 되돌리려면: bash scripts/restore-db.sh --undo $keep_as"
else
  printf '\n되살리기 취소 완료 (backend · HTTP 확인 통과). 취소 직전 DB는 %s 와 %s 에 남겨 두었습니다.\n' "$keep_as" "$undo_backup"
fi
echo "RESTORE_SUCCEEDED"
