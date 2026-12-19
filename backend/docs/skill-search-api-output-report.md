# 스킬 검색 API 결과 보고서

## 기준과 사전 조사

- 브랜치 `feature/be-skill-search-api`, 추적 브랜치 `origin/develop`, HEAD `01bae46038ee7cd36cbf626fac449cee6f6ea826`. 최초 Git 상태의 미추적 파일은 `skills.md` 한 개였다.
- `Skill`은 PostgreSQL 배열에 별칭과 직군 슬러그를 저장한다. 직군 API와 그 테스트에서 공개 `ListAPIView` 설정과 Envelope 검증 패턴을 확인했다.
- `EnvelopeJSONRenderer`는 성공 데이터에 Envelope를 적용한다. `api_exception_handler`는 DRF 검증 오류를 공통 400 응답으로 변환하고, `wrap_responses`는 문서의 성공·에러 응답에 같은 계약을 반영한다.
- 기존 Frontend `searchSkills`는 `skipAuth`로 요청을 보내며 공통 Axios Client가 Envelope의 `data`를 추출한다.

## 구현과 변경 파일

| 파일 | 변경 |
| --- | --- |
| `backend/apps/profiles/serializers.py` | 읽기 전용 응답 5개 필드 및 검색 파라미터 검증 |
| `backend/apps/profiles/selectors.py` | 별칭 원소별 검색, 6단계 DB 순위, 동률 정렬 및 SQL LIMIT |
| `backend/apps/profiles/views.py` | 공개 목록 뷰, 요청 검증 및 Swagger 파라미터 |
| `backend/apps/profiles/urls.py` | `GET /api/v1/skills/` 등록 |
| `backend/apps/profiles/tests/test_skill_search_api.py` | API, PostgreSQL 쿼리, OpenAPI 테스트 |
| `backend/docs/skill-search-api.md` | API 사용법과 실행·검증 명령 |
| `backend/docs/skill-search-api-output-report.md` | 검증 결과 |

## 인수 조건

| ID | 판정 | 실제 검증 근거 |
| --- | --- | --- |
| SA-AC01 | PASS | 익명 API 테스트 및 실제 HTTP의 `q=C%2B%2B`가 200을 반환했다. |
| SA-AC02 | PASS | 잘못된 JWT, 만료가 확인된 JWT, 승인 대기 JWT로 API 테스트와 실제 HTTP를 각각 호출해 200과 검색 결과를 확인했다. |
| SA-AC03 | PASS | API 테스트 및 실제 HTTP POST가 405였으며 호출 전후 전체 Skill 데이터가 같았다. |
| SA-AC04 | PASS | API 테스트와 실제 HTTP에서 `SUCCESS`, `message=null`, 배열 `data`를 확인했다. |
| SA-AC05 | PASS | 응답 JSON과 OpenAPI에 `id, slug, name, category, roles`만 있었으며 schema에서 5개 필드 모두 읽기 전용이었다. |
| SA-AC06 | PASS | 1순위 이름 일치 concept fixture가 순위 테스트와 실제 C++ HTTP 결과에서 제외됐다. |
| SA-AC07 | PASS | 순위 fixture의 이름 완전 일치 항목이 1순위 그룹에 포함됐다. |
| SA-AC08 | PASS | 이름이 `Z`인 슬러그 완전 일치 항목이 1순위 그룹에 포함됐다. |
| SA-AC09 | PASS | 별칭 완전 일치 항목은 이름·슬러그 완전 일치 다음, 접두어 일치보다 먼저 반환됐다. |
| SA-AC10 | PASS | 이름과 슬러그의 독립 접두어 항목이 각각 3순위로 반환됐다. |
| SA-AC11 | PASS | 별칭 접두어 항목이 4순위로 반환됐다. |
| SA-AC12 | PASS | 이름과 슬러그의 독립 부분 일치 항목이 각각 5순위로 반환됐다. |
| SA-AC13 | PASS | 별칭 부분 일치 항목이 6순위로 반환됐으며, 검색어가 두 별칭에 나뉘어 저장된 fixture는 결과에 없었다. |
| SA-AC14 | PASS | 혼합 대소문자 쿼리의 전체 순서가 기대값과 일치했다. 동일 별칭 fixture를 `is_strict` true/false로 각각 검색했다. |
| SA-AC15 | PASS | 한글 별칭 `파이썬`을 `이썬`으로 검색했다. |
| SA-AC16 | PASS | `C%2B%2B`, `C%23`, `.NET`에서 각각 C++, C#, .NET 항목을 API 테스트와 실제 HTTP에서 확인했다. |
| SA-AC17 | PASS | `%`, `_`, 역슬래시와 `' OR 1=1 --`를 검색해 6단계의 리터럴 일치 결과를 확인했다. Django 실행 경계에서 원문과 패턴이 SQL 파라미터로 전달됨을 검증했다. |
| SA-AC18 | PASS | 여러 별칭이 동시에 매칭된 스킬은 단일 ID로 반환됐다. 55개 fixture에도 각 스킬당 매칭 별칭 2개를 사용했다. |
| SA-AC19 | PASS | 6단계별 독립 fixture의 실제 순서를 ID 목록과 비교했다. 이름 완전 일치와 여러 별칭 매칭이 겹치면 1순위를 유지했다. 동률에서 이름, 같은 이름은 ID로 정렬되며 limit 3은 정렬된 상위 3개를 반환했다. |
| SA-AC20 | PASS | q 생략, 빈 문자열, 공백 입력 모두 200과 빈 배열이었다. |
| SA-AC21 | PASS | 매칭되지 않는 검색어에서 200과 빈 배열을 확인했다. |
| SA-AC22 | PASS | 앞뒤 공백이 붙은 100자 쿼리가 일치했다. 101자와 NUL은 400을 반환했고 DB 쿼리 수는 0이었다. 실제 HTTP에서 `%00`도 400이었다. |
| SA-AC23 | PASS | 55개가 매칭될 때 limit을 생략하면 상위 20개가 반환되고 실행 SQL에 `LIMIT 20`이 있었다. |
| SA-AC24 | PASS | 1·50을 허용했다. q를 생략한 상태에서 빈 값, `1.0`, `2.00`, `1.2`, `1e1`, `-1`, `0`, `51`, `x`는 DB 쿼리 없이 400이었다. 기본 DRF `IntegerField`는 `1.0`을 1로 받아들이는 것을 확인했다. |
| SA-AC25 | PASS | PostgreSQL 실행 SQL에서 필터, `CASE`, `unnest`/ `EXISTS`, `ORDER BY`, `LIMIT`을 캡처했다. 반환 수 1·20·50에서 각각 쿼리 1개였으며 결과 순서와 roles도 일치했다. |
| SA-AC26 | PASS | DB 쿼리 0회로 schema를 생성했다. 공개 GET, 선택 파라미터의 제약·기본값, 200 배열 Envelope, 공통 400 schema, 페이지 및 401/403 미노출을 확인했다. 실제 HTTP 400에도 공통 에러 형식이 적용됐다. |
| SA-AC27 | PASS | 직군 API 14개, Backend 전체 403개, Ruff 및 `git diff --check`가 통과했다. 변경 파일 7개가 허용 범위에 해당한다. |

## 실행 결과

Python 3.12.16, Django 5.2.19, DRF 3.18.3, PostgreSQL 16.16을 사용했다. 명령은 격리 Python 컨테이너의 `/src/backend`에서 실행했다.

| 명령 | 결과 | 시간 | 종료 코드 |
| --- | --- | --- | --- |
| `python -m pip install --no-cache-dir -r requirements.txt` | 기존 requirements 설치 완료 | 개별 시간 미측정 | 0 |
| `python manage.py migrate --noinput` | PostgreSQL 연결 및 마이그레이션 적용 | 개별 시간 미측정 | 0 |
| `python -m pytest -q -p no:cacheprovider apps/profiles/tests/test_skill_search_api.py` | 32 passed | 1.98초 | 0 |
| `python -m pytest -q -p no:cacheprovider apps/profiles/tests/test_job_role_api.py` | 14 passed | 1.61초 | 0 |
| `python -m pytest -q -p no:cacheprovider` | 403 passed, 경고 1건 | 8.39초 | 0 |
| `ruff check --no-cache .` | All checks passed | 개별 시간 미측정 | 0 |
| `python manage.py spectacular --validate --file /tmp/wekey-skill-schema.yaml` | OpenAPI 검증 통과 | 개별 시간 미측정 | 0 |
| Django runserver + `urllib.request` | HTTP 요청 10건의 상태와 응답 검증 | OpenAPI CLI 포함 도구 실행 7.35초 | 0 |

첫 마이그레이션 시 `BooleanField` import 오류로 종료 코드 1이 발생했다. 올바른 `django.db.models` 경로로 고친 뒤 성공했다. 첫 신규 테스트는 32 passed(2.22초)였으며, 첫 Ruff 실행은 테스트의 101자 줄 한 곳을 보고했다. 해당 줄을 수정한 뒤 신규·직군·전체 테스트와 Ruff를 재실행했다. 전체 회귀의 경고 1건은 기존 계정 관리자 테스트에서 발생한 Django 6.0 URL 기본 스킴 변경 예고다. pip는 컨테이너 내 root 설치 경고와 업데이트 알림을 출력했다.

## PostgreSQL 실행 SQL

`q=C++&limit=1`을 실행해 결과 `http-cpp` 1건과 SQL 1개를 캡처했다. 실행 SQL은 응답에 필요한 5개 열만 조회했다. 아래는 실행 SQL의 핵심 절을 발췌한 것이다.

```sql
WHERE (NOT ("skill"."category" = 'concept') AND CASE … END IS NOT NULL)
-- 별칭 완전 일치 분기
WHEN EXISTS (
  SELECT 1 FROM unnest("skill"."aliases") AS skill_alias(value)
  WHERE skill_alias.value ILIKE 'C++'
) THEN 2
ORDER BY CASE … END ASC, "skill"."name" ASC, "skill"."id" ASC LIMIT 1
```

위 SQL은 Django의 실행 로그가 표시한 값이다. 별도 `connection.execute_wrapper` 테스트에서 실행 전 SQL과 파라미터를 각각 캡처해 특수문자 및 SQL Injection 형태의 입력이 패턴 파라미터로 전달됨을 확인했다. 55개 fixture 테스트에서는 limit 1·20·50 각각의 실제 ID 순서와 쿼리 1개를 검증했다.

## 실제 HTTP와 Swagger

- 격리 Python 컨테이너의 `127.0.0.1:8000`에서 Django 개발 서버에 TCP HTTP 요청을 보냈다.
- 스킬 GET 200 응답 5건은 C++ 익명 및 승인 대기 JWT 요청, C# 잘못된 JWT 요청, .NET 만료 JWT 요청, q 생략 요청이었다.
- `limit=1.0`과 NUL은 공통 400 응답, POST는 405였다. POST 전후 Skill 데이터가 동일했다.
- `/api/schema/` 200 JSON에서 스킬 검색 operation을 검증했고, `/api/docs/` 200 HTML에서 schema URL 참조를 확인했다. 응답 필드의 읽기 전용 여부는 schema 생성 테스트에서 검증했다.

## Docker 격리 및 정리

- 기본 샌드박스의 Docker named pipe 접근이 거부되어 승인된 Docker 실행으로 검증했다.
- `wekey-skill-api-01bae46-net`, `wekey-skill-api-01bae46-pg`, `wekey-skill-api-01bae46-py`를 생성했다. PostgreSQL은 tmpfs에 저장하고 호스트 포트를 공개하지 않았다. Python 컨테이너의 저장소 마운트는 읽기 전용이었다.
- 검증 후 두 컨테이너를 중지해 `--rm`으로 제거하고 전용 네트워크를 삭제했다. 정리 전후 기존 컨테이너 34개의 ID·상태, 네트워크 18개의 ID·이름, 볼륨 71개의 이름이 일치했다. 최초 실행 중이던 기존 컨테이너 3개도 같은 ID로 실행 중이었다.

## Git 검증

Git 소유권 경고는 해당 명령에만 `-c safe.directory=…`를 지정해 해소했다. `git diff --check`는 출력 없이 종료 코드 0이었다. 신규 파일도 `git diff --no-index --check -- /dev/null <파일>`로 별도 확인했다. 이 모드의 종료 코드 1은 새 파일과 빈 파일 간 차이를 나타낸다. 공백 오류 출력은 없었다. 새 LF 파일에 Windows 작업 트리의 CRLF 변환 안내가 출력됐다.

`git diff --stat`

```text
 backend/apps/profiles/serializers.py | 31 +++++++++++++++++++++++++++++--
 backend/apps/profiles/urls.py        |  3 ++-
 backend/apps/profiles/views.py       | 30 ++++++++++++++++++++++++++++--
 3 files changed, 59 insertions(+), 5 deletions(-)
```

미추적 산출물은 위 집계에서 제외된다. 별도 diff 집계는 selector 50줄, 테스트 279줄, API 문서 75줄이다. 이 보고서도 미추적 상태다.

`git status --short --branch --untracked-files=all`

```text
## feature/be-skill-search-api...origin/develop
 M backend/apps/profiles/serializers.py
 M backend/apps/profiles/urls.py
 M backend/apps/profiles/views.py
?? backend/apps/profiles/selectors.py
?? backend/apps/profiles/tests/test_skill_search_api.py
?? backend/docs/skill-search-api-output-report.md
?? backend/docs/skill-search-api.md
?? skills.md
```

## 미검증 범위와 후속 작업

SA-AC01~27의 미검증 항목은 없다. MR !33의 출시 사전 130개 통합 검증, 실제 회원가입 E2E, MR !32 배포 리뷰, seed 실행 연동, 문맥 기반 탐지, 단독 C 오탐 개선, 인덱스·캐시는 후속 범위다. Swagger는 HTML과 제공되는 schema를 HTTP로 확인했으며, 브라우저에서 인터랙티브 UI를 조작하는 검증은 이번 실행 범위에 포함하지 않았다.
