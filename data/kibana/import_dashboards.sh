#!/bin/sh
# Kibana에 WeKey 반 활동 대시보드(데이터 뷰 · 시각화 8개 · 대시보드)를 넣는다. 같은 id면 덮어쓴다.
#
# 먼저 할 것
#   1. ES · Kibana 띄우기: docker compose -f data/docker-compose-elasticsearch.yml up -d
#   2. 반 활동 인덱스 채우기: cd backend && python manage.py sync_activity_index
#
# 사용: sh data/kibana/import_dashboards.sh [Kibana 주소, 기본 http://localhost:5601]
# 열기: {Kibana 주소}/app/dashboards#/view/wekey-class-activity
#
# 대시보드를 Kibana에서 고친 뒤에는 다시 내보내 이 폴더의 ndjson을 바꾼다.
#   curl -s -X POST "$KIBANA_URL/api/saved_objects/_export" -H 'kbn-xsrf: true' \
#     -H 'content-type: application/json' \
#     -d '{"objects":[{"type":"dashboard","id":"wekey-class-activity"}],
#          "includeReferencesDeep":true,"excludeExportDetails":true}' \
#     > data/kibana/wekey-class-activity.ndjson
set -eu

KIBANA_URL="${1:-${KIBANA_URL:-http://localhost:5601}}"
DIR="$(cd "$(dirname "$0")" && pwd)"

response="$(curl -fsS -X POST "$KIBANA_URL/api/saved_objects/_import?overwrite=true" \
  -H 'kbn-xsrf: true' \
  --form file=@"$DIR/wekey-class-activity.ndjson")"
echo "$response"

# HTTP 200이어도 일부 객체가 실패하면 success가 false다 (errors에 실패한 객체가 온다)
case "$response" in
  *'"success":true'*) ;;
  *)
    echo "대시보드 가져오기 실패: 위 응답의 errors를 확인하세요." >&2
    exit 1
    ;;
esac
echo "열기: $KIBANA_URL/app/dashboards#/view/wekey-class-activity"
