# deploy.sh · restore-db.sh가 같이 쓰는 함수. 직접 실행하지 않고 source 한다.
#
# 쓰기 전에 각 스크립트가 정해 두는 값
#   ROOT          레포 루트 (이미 cd 해 둔 상태)
#   fail()        실패 처리 (스크립트마다 표시 · 종료 코드가 다르다)

# 운영 HTTPS 설정을 항상 겹쳐 쓴다 (.env의 COMPOSE_FILE과 같은 값)
export COMPOSE_FILE="docker-compose.yml:docker-compose.prod.yml"
# 어느 폴더 · 어느 계정에서 실행해도 같은 컨테이너 · DB를 건드리므로 잠금은 서버에 하나만 둔다
LOCK_FILE="${DEPLOY_LOCK:-/var/lib/wekey/deploy.lock}"
HAVE_LOCK=0  # 잠금을 잡은 뒤에만 임시 백업을 지운다 (다른 작업의 파일을 건드리지 않게)
# 서버 안에서 443으로 상태를 확인할 주소 (보통 그대로 둔다)
CHECK_ADDR="${DEPLOY_CHECK_ADDR:-127.0.0.1}"
# 이미지에 붙는 커밋 라벨 (backend/Dockerfile의 LABEL)
# docker inspect 형식 문자열에 그대로 들어가므로 외부 값으로 바꾸지 않는 고정 상수로 둔다
readonly COMMIT_LABEL="org.wekey.commit"

compose() { docker compose "$@"; }
log() { printf '\n==> %s\n' "$*"; }

# 배포 · 복원이 겹치지 않게 서버에 하나 있는 잠금을 잡는다. 프로세스가 끝나면 자동으로 풀린다
take_lock() {
  [[ -f "$LOCK_FILE" ]] || fail "$LOCK_FILE 이 없습니다. sudo bash scripts/server-setup.sh 를 한 번 실행해 주세요."
  # >>: 파일을 비우지 않고 연다 (다른 계정이 만든 잠금 파일도 그룹 쓰기 권한으로 연다)
  # 파일은 있어도 권한이 없으면 열기가 실패한다. 그냥 두면 set -e로 안내 없이 끝나므로 직접 알려 준다
  { exec 9>>"$LOCK_FILE"; } 2>/dev/null \
    || fail "$LOCK_FILE 을 열 수 없습니다. 이 계정이 docker 그룹인지(id), 다시 접속했는지 확인해 주세요."
  flock -n 9 || fail "다른 배포나 DB 복원이 진행 중입니다. 끝난 뒤 다시 실행해 주세요."
  HAVE_LOCK=1
}

# compose가 .env를 해석한 최종 설정(JSON)을 읽어 둔다. git pull 뒤에는 다시 부른다
load_config() {
  # One opt-in for deploy and restore; re-evaluate after git pull.
  export COMPOSE_FILE="docker-compose.yml:docker-compose.prod.yml"
  if [[ "${WEKEY_ENABLE_ROLE_MODEL:-0}" == "1" ]]; then
    [[ -f "$ROOT/docker-compose.roles.yml" ]] || fail "docker-compose.roles.yml이 없습니다."
    export WEKEY_ROLE_MODEL_PATH="${WEKEY_ROLE_MODEL_PATH:-$ROOT/backend/role_model.json}"
    [[ -f "$WEKEY_ROLE_MODEL_PATH" && -r "$WEKEY_ROLE_MODEL_PATH" && -s "$WEKEY_ROLE_MODEL_PATH" ]] \
      || fail "직군 추천 모델 파일을 읽을 수 없습니다."
    export COMPOSE_FILE="$COMPOSE_FILE:docker-compose.roles.yml"
  elif [[ "${WEKEY_ENABLE_ROLE_MODEL:-0}" != "0" ]]; then
    fail "WEKEY_ENABLE_ROLE_MODEL은 0 또는 1이어야 합니다."
  fi
  compose_json="$(compose config --format json)" || fail "compose 설정 오류 (docker compose config 실패)"
}

# 설정 JSON에서 값을 꺼낸다. .env를 직접 읽으면 따옴표 · 주석 · ${변수} 처리가 compose와 달라질 수 있어서,
# 컨테이너가 실제로 받을 값과 같은 값을 쓴다 (비밀값은 출력하지 않음)
#   config_value project                     : compose 프로젝트 이름 (이미지 라벨 · 볼륨 이름 앞부분)
#   config_value volume <볼륨 키>             : 실제 Docker 볼륨 이름 (예: wekey_pgdata)
#   config_value image <서비스>               : 서비스 이미지 이름 (예: wekey-backend)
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
    if kind == "image":
        print(svc.get("image") or "")
    elif kind == "env":
        print((svc.get("environment") or {}).get(args[1]) or "")
    else:
        print(next((v["source"] for v in svc.get("volumes", []) if v.get("target") == args[1]), ""))
' "$@" <<<"$compose_json"
}

# ALLOWED_HOSTS의 첫 값을 서비스 도메인으로 보고 HTTP 확인에 쓴다
service_domain() {
  local domain
  domain="$(config_value env backend ALLOWED_HOSTS | cut -d, -f1 | tr -d '[:space:]')"
  [[ -n "$domain" ]] || fail ".env의 ALLOWED_HOSTS가 비어 있습니다."
  # curl 주소 · --resolve에 그대로 들어가므로 도메인 문자만 받는다 (Django의 '*' · '.example.com' 같은 패턴도 안 됨)
  [[ "$domain" =~ ^[A-Za-z0-9]([A-Za-z0-9-]*[A-Za-z0-9])?(\.[A-Za-z0-9]([A-Za-z0-9-]*[A-Za-z0-9])?)+$ ]] \
    || fail "ALLOWED_HOSTS의 첫 값은 도메인이어야 합니다 (지금: $domain). 예: wekey.example.com"
  printf '%s' "$domain"
}

# 이미지(이름 또는 ID)에 붙은 커밋 라벨. 이미지가 없으면 실패
# 라벨이 없거나(라벨을 붙이기 전 이미지) unknown(GIT_SHA 없이 빌드)이면 빈 값
image_commit() {
  docker image inspect -f "{{ index .Config.Labels \"$COMMIT_LABEL\" }}" "$1" 2>/dev/null \
    | sed -e 's/^<no value>$//' -e 's/^unknown$//'
}

# 지금 떠 있는(running) backend 컨테이너의 이미지 ID. 떠 있지 않으면 빈 값, 조회 실패면 실패
running_backend_image() {
  local id
  id="$(compose ps -q --status running backend)" || return 1
  [[ -n "$id" ]] || return 0
  docker inspect -f '{{.Image}}' "$id"
}

# 서버 안에서 443으로 바로 확인한다. -k로 인증서 검증을 건너뛴다: Origin 인증서는 Cloudflare Origin CA가 서명해
# 공개 신뢰 목록에 없어서, 서버에 제대로 있어도 curl 검증은 항상 실패한다. 인증서가 없으면 nginx가 아예 뜨지 않아
# 여기까지 오지 않는다. 확인 대상은 같은 서버(127.0.0.1)라 중간자 위험도 없다
# $1: 경로, $2: 요청 하나의 최대 시간(초, 기본 10)
http_code() {
  curl -sk -o /dev/null -w '%{http_code}' --max-time "${2:-10}" --resolve "$domain:443:$CHECK_ADDR" \
    "https://$domain$1" || true
}

# web까지 실제 HTTP로 확인한다 (domain이 정해져 있어야 한다)
#   1. 관리자 로그인 화면 200: nginx → backend (DB를 읽지 않는 화면). 뜰 때까지 다시 시도한다
#   2. 대표 API(로그인 없이 열리는 직군 목록) 200: nginx → backend → DB(ORM), 한 번 (최대 10초)
# 걸리는 시간은 최대 약 70초 (1단계 60초 + 2단계 10초). 1단계는 시도 횟수가 아니라 마감 시각으로 세고,
# 요청 하나도 남은 시간을 넘지 않게 해서 curl 대기 시간까지 60초 안에 들어간다
check_http() {
  local code="" left deadline=$((SECONDS + 60))
  while (( (left = deadline - SECONDS) > 0 )); do
    code="$(http_code /django-admin/login/ $(( left < 5 ? left : 5 )))"
    [[ "$code" == "200" ]] && break
    (( deadline - SECONDS > 2 )) || break  # 남은 시간이 쉬는 시간보다 짧으면 다시 시도하지 않는다
    sleep 2
  done
  if [[ "$code" != "200" ]]; then
    echo "HTTP 확인 실패: 관리자 로그인 화면 응답 ${code:-없음}" >&2
    return 1
  fi
  code="$(http_code /api/v1/job-roles/)"
  if [[ "$code" != "200" ]]; then
    echo "HTTP 확인 실패: 대표 API(/api/v1/job-roles/) 응답 $code" >&2
    return 1
  fi
}

# 떠 있는 backend 컨테이너 설정 그대로 확인한다
#   SELECT 1 (DB 접속 · 인증), migrate --check (적용 안 된 마이그레이션이 있으면 실패)
# 파이썬 코드는 따옴표가 겹치지 않게 heredoc으로 변수에 받아 -c로 넘긴다.
# 표준 입력으로 넘기지 않는 이유: manage.py shell은 시작 순간 입력이 아직 도착하지 않았으면 대화형 셸로 바뀌어,
# 예외가 나도 종료 코드 0으로 끝날 수 있다 (확인이 잘못 통과)
check_backend_db() {
  local code
  code="$(cat <<'PY'
from django.db import connection
connection.cursor().execute("SELECT 1")
PY
)"
  compose exec -T backend python manage.py shell -c "$code" \
    && compose exec -T backend python manage.py migrate --check >/dev/null || return 1
  if [[ "${WEKEY_ENABLE_ROLE_MODEL:-0}" == "1" ]]; then
    compose exec -T backend python -c 'import json, os; from pathlib import Path; from apps.profiles.role_ranking import rank_roles; model=json.loads(Path(os.environ["JOB_ROLE_MODEL_FILE"]).read_text(encoding="utf8")); assert rank_roles(model, model["vocabulary"])'
  fi
}

# Redis 채널 레이어로 메시지를 보내고 다시 받아 본다 (채팅 실시간 전달이 쓰는 길)
check_channel_layer() {
  local code
  code="$(cat <<'PY'
import asyncio
from channels.layers import get_channel_layer

async def main():
    layer = get_channel_layer()
    channel = await layer.new_channel()
    await layer.send(channel, {'type': 'deploy.check'})
    message = await asyncio.wait_for(layer.receive(channel), timeout=5)
    assert message['type'] == 'deploy.check'

asyncio.run(main())
PY
)"
  compose exec -T backend python manage.py shell -c "$code"
}

# 커밋 안 된 수정 · 새 파일이 있으면 HEAD와 다른 코드가 빌드된다. .env · backups/는 .gitignore라 안 잡힌다
# git status는 특이한 경로를 따옴표 · 이스케이프로 감싸 한 줄에 하나씩 준다. 개수와 앞 10줄만 보여 준다
require_clean_tree() {
  local dirty count
  dirty="$(git status --porcelain)" || fail "git 상태를 읽지 못했습니다."
  [[ -z "$dirty" ]] && return 0
  count="$(printf '%s\n' "$dirty" | wc -l | tr -d ' ')"
  fail "커밋되지 않은 변경이 ${count}개 있습니다. 서버에서는 코드를 고치지 않습니다 (앞 10개):
$(printf '%s\n' "$dirty" | head -n 10)"
}

# backend 컨테이너가 떠서 DB 확인을 통과할 때까지 기다린다
# 60초가 지나면 새 시도를 하지 않는다 (시도 횟수가 아니라 마감 시각으로 센다)
wait_backend_db() {
  local deadline=$((SECONDS + 60))
  while (( SECONDS < deadline )); do
    [[ -n "$(compose ps -q --status running backend 2>/dev/null)" ]] && check_backend_db 2>/dev/null && return 0
    sleep 2
  done
  return 1
}

# 서비스 DB를 백업 파일로 남긴다. $1: 최종 파일 경로 (이미 있으면 실패)
# 임시 파일(.으로 시작해 백업 목록 wekey-*.sql.gz에 안 잡힘)에 먼저 쓰고, gzip 검사와 덤프 끝 표시 검사를
# 통과해야 최종 이름으로 바꾼다. 실패하면 임시 파일을 지우고 1을 돌려준다
backup_db() {
  local dest="$1" tmp
  [[ ! -e "$dest" ]] || { echo "같은 이름의 백업이 이미 있습니다: $dest" >&2; return 1; }
  mkdir -p backups && chmod 700 backups
  tmp="$(mktemp backups/.wekey-XXXXXX.sql.gz.partial)" || return 1
  # 컨테이너 안의 POSTGRES_USER · POSTGRES_DB를 그대로 쓴다. pipefail이라 pg_dump 실패도 잡힌다
  if ! compose exec -T postgres sh -c 'pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB"' | gzip > "$tmp"; then
    echo "pg_dump가 실패했습니다." >&2; rm -f -- "$tmp"; return 1
  fi
  # 압축 파일이 깨지지 않았고 덤프 끝 표시까지 들어 있는지 (디스크 부족 등으로 잘린 백업 방지)
  # grep -q를 파이프 끝에 두면 pipefail에서 앞 명령이 SIGPIPE로 실패할 수 있어 입력으로 넘긴다
  if ! gzip -t "$tmp" || ! grep -q "PostgreSQL database dump complete" < <(gzip -dc "$tmp" | tail -n 5); then
    echo "백업 파일이 손상됐거나 끝까지 저장되지 않았습니다." >&2; rm -f -- "$tmp"; return 1
  fi
  # 같은 파일 시스템 안의 mv는 한 번에 바뀌어, 최종 이름에는 검사를 통과한 파일만 생긴다
  mv -n -- "$tmp" "$dest" || true
  if [[ -e "$tmp" ]]; then
    echo "백업 이름을 확정하지 못했습니다: $dest" >&2; rm -f -- "$tmp"; return 1
  fi
  echo "백업: $dest ($(du -h "$dest" | cut -f1))"
}
