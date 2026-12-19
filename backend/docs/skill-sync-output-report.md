# 스킬 사전 동기화 결과 보고서

## 사전 확인

- 작업 브랜치는 `feature/be-skill-sync`이고 HEAD와 기준 커밋은 모두 `01bae46038ee7cd36cbf626fac449cee6f6ea826`이다. HEAD는 MR !26에 해당하는 스킬 사전 브랜치의 develop 병합 커밋이다. 작업 시작 전에 `skills.md`가 미추적 상태였다.
- `Skill.slug`는 고유하며 `parent`는 nullable 자기 참조 FK다. `roles`와 `aliases`는 PostgreSQL 배열이다. `UserSkill`은 사용자와 스킬을 참조하며 숙련도 `level`을 저장한다. `TimeStampedModel`은 생성 시 `created_at`을, 저장 시 `updated_at`을 설정한다.
- 기존 pytest는 `config.settings.dev`와 PostgreSQL을 사용한다. Backend 테스트 fixture는 메모리 채널 계층과 로컬 메모리 캐시를 사용한다.
- 공통 모듈의 `load_dictionary(path)`는 검증된 스킬 목록을 반환한다. `DEFAULT_PATH`는 `data/config/skills.yaml`을 가리킨다. `DictionaryError`로 파일과 스키마 오류를 보고한다. 공통 로더는 빈 목록을 허용하므로 명령에서 별도로 거부한다.
- Data는 `data/requirements.txt`에 버전 제한 없이 PyYAML을 선언한다. Backend는 기존에 PyYAML을 직접 선언하지 않았다. Python 3.12에서 `PyYAML==6.0.3` 설치와 공통 사전 테스트를 검증했다.

## 구현

- 프로젝트 루트를 PYTHONPATH에 포함하는 A안을 적용했다. pytest는 `[".", ".."]`로 설정하고, Ruff는 `data`를 first-party로 분류한다.
- YAML 전체를 먼저 검증한 다음 단일 트랜잭션에서 슬러그로 기존 행을 조회한다. 기본 필드는 변경 열과 `updated_at`만 저장하고, 두 번째 단계에서는 달라진 부모 FK만 저장한다. 변경 없는 행과 YAML에 없는 행은 값을 보존한다.
- dry-run은 DB 조회와 비교로 결과를 산출한다. 일반 실행은 커밋 후에 CREATE, UPDATE, SKIP 및 MISSING을 집계해 출력한다. MISSING은 표준 오류에 출력한다. 검증 및 DB 저장 오류는 Django `CommandError`로 처리한다.

## 변경 파일

| 파일 | 내용 |
| --- | --- |
| `backend/apps/profiles/management/__init__.py` | 관리 명령 패키지 |
| `backend/apps/profiles/management/commands/__init__.py` | 명령 패키지 |
| `backend/apps/profiles/management/commands/sync_skills.py` | 동기화 명령 |
| `backend/apps/profiles/tests/test_sync_skills.py` | PostgreSQL 인수 테스트 |
| `backend/pyproject.toml` | pytest 경로 및 Ruff 모듈 분류 |
| `backend/requirements.txt` | PyYAML 버전 고정 |
| `backend/docs/skill-sync.md` | 실행 방법 |
| `backend/docs/skill-sync-output-report.md` | 결과 보고서 |

## 인수 조건

아래 테스트 이름은 `backend/apps/profiles/tests/test_sync_skills.py` 기준이다.

| ID | 판정 | 검증 근거 |
| --- | --- | --- |
| AC33 | PASS | `test_release_dictionary_and_idempotency`에서 빈 PostgreSQL DB에 130개 생성. YAML의 전체 필드와 별칭 361개, strict 37개, non-strict 93개를 대조했다. 실제 CLI도 130개 생성했다. |
| AC34 | PASS | `test_changed_columns_and_existing_references`에서 UPDATE 1건의 SET 절에 `name`, `roles`, `is_strict`, `updated_at`이 들어가고 슬러그, 분류, 별칭, 부모는 제외됨을 확인했다. `created_at`은 보존되고 `updated_at`은 증가했다. |
| AC35 | PASS | 출시 사전 재실행에서 SKIP 로그 130건과 쓰기 SQL 0건을 확인했다. |
| AC36 | PASS | 동일 슬러그를 수정한 뒤 기존 PK를 비교했다. |
| AC37 | PASS | 기존 `UserSkill` 행의 스킬 FK, 사용자 FK, 숙련도 및 타임스탬프를 포함한 전체 행을 비교했다. |
| AC38 | PASS | 출시 사전 재실행 전후 전체 행 스냅샷이 동일했다. 실제 CLI 재실행도 130개 모두 SKIP했다. |
| AC39 | PASS | 재실행 스냅샷에서 SKIP 130건의 `updated_at` 보존을 확인했다. |
| AC40 | PASS | `test_changed_columns_and_existing_references`에서 표준 오류의 MISSING 로그와 누락 스킬의 전체 행 보존을 확인했다. |
| AC41 | PASS | `test_dry_run_has_same_plan_without_writes`에서 INSERT, UPDATE, DELETE 0건, 전체 스냅샷 보존 및 실제 실행과 동일한 계획을 확인했다. |
| AC42 | PASS | 기본 필드 단계에서 공통 검증을 통과하는 NUL 문자열을 저장할 때 실패를 확인했다. 부모 단계에서는 앞선 수정과 삽입을 확인하고 PostgreSQL 오류를 발생시켜 두 단계 모두 전체 행이 복원됨을 검증했다. |
| AC43 | PASS | `test_parent_link_and_clear`에서 자식이 YAML상 먼저 나올 때 FK가 연결되고 부모만 제거하면 UPDATE 1건으로 집계됨을 확인했다. |
| AC44 | PASS | CREATE, UPDATE, SKIP, MISSING, ERROR 및 요약을 확인했다. 외부 트랜잭션을 롤백할 때 성공 출력을 내보내지 않았으며, CLI 실패 종료 코드는 1이었다. |
| SY-AC01 | PASS | 명령에서 `data.common.skill_dictionary`의 세 공개 심볼을 직접 사용한다. PYTHONPATH를 해제한 pytest와 루트를 지정한 CLI가 모두 실행됐다. |
| SY-AC02 | PASS | 경로를 생략한 출시 사전 테스트 및 실제 CLI에서 기본 YAML을 읽었다. |
| SY-AC03 | PASS | 사용자 지정 YAML 경로를 사용해 생성, 수정, dry-run 및 부모 관계를 검증했다. |
| SY-AC04 | PASS | YAML 구문 오류, 중복 YAML 키, 없는 부모 슬러그 및 없는 파일을 DB 조회 전에 거부했다. |
| SY-AC05 | PASS | 빈 스킬 목록을 DB 조회 전에 거부했다. |
| SY-AC06 | NOT RUN | MR !32 머지 후 배포 이미지 내부에서 공통 모듈과 YAML 접근 확인. |
| SY-AC07 | NOT RUN | MR !32 머지 후 backend-init과 Backend 시작 순서 확인. |
| SY-AC08 | NOT RUN | MR !32 머지 후 초기화 실패 시 Backend 시작 차단 확인. |
| SY-AC09 | PASS | Backend 전체 383개 통과, 종료 코드 0. |
| SY-AC10 | PASS | Git 변경 파일과 기준 커밋을 대조해 모델, Migration, YAML 및 공통 Validator가 유지됨을 확인했다. |

## 실행 명령 및 결과

Python 3.12.16, Django 5.2.19, PostgreSQL 16.16을 사용했다. 아래 명령은
프로젝트 루트에서 PowerShell로 실행한다. `$net`, `$pg`, `$runner`는 이번 검증 전용 이름이다.
재현 시에는 사용 중인 이름과 겹치지 않게 지정한다.

```powershell
$net = 'wekey-skill-sync-check-net'
$pg = 'wekey-skill-sync-check-pg'
$runner = 'wekey-skill-sync-check-python'
docker network create $net
docker run -d --name $pg --network $net --tmpfs /var/lib/postgresql/data -e POSTGRES_DB=skill_sync -e POSTGRES_USER=skill_sync -e POSTGRES_PASSWORD=skill_sync postgres:16-alpine
docker run -d --name $runner --network $net --mount "type=bind,source=$((Get-Location).Path),target=/repo,readonly" -w /repo/backend -e PYTHONPATH=/repo -e PYTHONDONTWRITEBYTECODE=1 -e POSTGRES_HOST=$pg -e POSTGRES_PORT=5432 -e POSTGRES_DB=skill_sync -e POSTGRES_USER=skill_sync -e POSTGRES_PASSWORD=skill_sync python:3.12-slim sleep infinity
docker exec $runner python -m pip install --disable-pip-version-check -r requirements.txt
docker exec $pg pg_isready -h 127.0.0.1 -U skill_sync -d skill_sync
docker exec $pg psql -U skill_sync -d skill_sync -Atc 'SHOW server_version'
docker exec $runner python --version
docker exec $runner ruff check --no-cache .
docker exec $runner env -u PYTHONPATH python -m pytest -q -p no:cacheprovider apps/profiles/tests/test_sync_skills.py
docker exec $runner env -u PYTHONPATH python -m pytest -q -p no:cacheprovider
docker exec -w /tmp -e PYTHONPATH=/repo/data $runner python -m pytest -c /dev/null -q -p no:cacheprovider /repo/data/tests/test_skill_dictionary.py
docker exec $runner python manage.py migrate --noinput --verbosity 0
docker exec $runner python manage.py sync_skills --dry-run
docker exec $runner python manage.py sync_skills
docker exec $runner python manage.py sync_skills
docker exec $runner python manage.py sync_skills --path /tmp/nonexistent-skills.yaml
docker rm -f -v $runner $pg
docker network rm $net
docker ps --no-trunc
```

| 검증 | 판정 | 최종 결과 | 종료 코드 |
| --- | --- | --- | --- |
| 의존성 설치 | PASS | Backend requirements 전체 설치 | 0 |
| PostgreSQL 준비 상태 | PASS | 연결 수락 | 0 |
| Ruff | PASS | All checks passed | 0 |
| 동기화 테스트 | PASS | 12 passed, 4.61초 | 0 |
| Backend 전체 | PASS | 383 passed, 1 warning, 18.02초 | 0 |
| Data 공통 Validator | PASS | 17 passed, 153 subtests passed, 1.96초 | 0 |
| 격리 DB migrate | PASS | 마이그레이션 완료 | 0 |
| CLI dry-run | PASS | total=130, CREATE=130, UPDATE=0, SKIP=0, MISSING=0 | 0 |
| CLI 최초 적용 | PASS | total=130, CREATE=130, UPDATE=0, SKIP=0, MISSING=0 | 0 |
| CLI 재실행 | PASS | total=130, CREATE=0, UPDATE=0, SKIP=130, MISSING=0 | 0 |
| CLI 파일 오류 | PASS | 없는 입력 파일을 ERROR로 보고 | 1 (기대값) |

최초 Ruff 실행은 테스트 파일의 줄 길이 오류 2건으로 종료 코드 1을 반환했다. 최초 동기화
테스트는 11 passed, 1 failed, 전체 Backend는 382 passed, 1 failed, 1 warning으로
각각 종료 코드 1을 반환했다. 실패 주입 조건이 UPDATE의 컬럼 순서를 가정한 테스트를
수정하고 다시 실행했다. 최초 Data 테스트는 읽기 전용 작업 디렉터리에 임시 파일을 만들려다
16 passed, 1 failed, 146 subtests passed, 종료 코드 1을 반환했다. 컨테이너 내부
`/tmp`에서 재실행했다. Backend 전체의 경고 1건은 기존 계정 관리자 테스트에서 발생한
Django 6.0 URL 기본 스킴 변경 예정 경고다.

## 기존 리소스 보존

권한 상승 없는 최초 `docker ps --no-trunc`는 Docker 엔진 접근 거부로 종료 코드 1을
반환했다. 승인된 조회에서 다음 컨테이너가 실행 중임을 확인했다.

| 컨테이너 | ID 앞 12자리 | 이미지 |
| --- | --- | --- |
| `wekey-seed-verify-pg-b89c2ba` | `67dd7e6ce48e` | `postgres:16-alpine` |
| `wekey-profiles-py-8f16ef` | `58b7d557e2e8` | `python:3.12-slim` |
| `wekey-profiles-pg-8f16ef` | `3507a22a4da1` | `postgres:16-alpine` |

기존 컨테이너와 DB에 접속하거나 기존 컨테이너, 볼륨, 네트워크를 수정하지 않았다.
테스트 컨테이너끼리 전용 네트워크로 연결했고 PostgreSQL 데이터 디렉터리는 tmpfs를
사용했다. 호스트에 DB 포트를 공개하지 않았으며 소스는 읽기 전용으로 마운트했다.
테스트 컨테이너 2개와 전용 네트워크를 정리했다. 두 정리 명령은 종료 코드 0을 반환했고
최종 `docker ps --no-trunc`에서 기존 컨테이너 3개의 ID와 실행 상태를 다시 확인했다.

## 배포 연동 후속 작업 및 제약

MR !32 머지 후 Backend 빌드 컨텍스트를 루트로 설정하고, Backend 코드와 공통 Validator 및
YAML을 이미지에 포함한다. `/app` 작업 디렉터리와 media/staticfiles 경로를 유지하고
PYTHONPATH를 설정한다. `migrate → sync_skills → collectstatic → backend start` 순서와
초기화 실패 시 Backend 시작 차단을 검증한다.

이번 작업의 Docker 검증은 격리 테스트 컨테이너에서 수행했다. 배포 Dockerfile, Compose,
dockerignore 및 nginx 설정은 변경하지 않았다. 동기화는 단일 초기화 서비스 실행을
전제로 하며 동시 초기화는 검증 범위에 포함하지 않았다.

## 최종 Git 확인

- `git diff --check`는 출력 없이 종료 코드 0을 반환했다.
- `git diff --stat`는 추적 파일 2개에서 3줄 추가, 2줄 삭제로 종료 코드 0을 반환했다. 신규 파일은 아래 상태에 표시된다.
- `git status --short --branch --untracked-files=all`은 종료 코드 0을 반환했다.

```text
## feature/be-skill-sync...origin/develop
 M backend/pyproject.toml
 M backend/requirements.txt
?? backend/apps/profiles/management/__init__.py
?? backend/apps/profiles/management/commands/__init__.py
?? backend/apps/profiles/management/commands/sync_skills.py
?? backend/apps/profiles/tests/test_sync_skills.py
?? backend/docs/skill-sync-output-report.md
?? backend/docs/skill-sync.md
?? skills.md
```
