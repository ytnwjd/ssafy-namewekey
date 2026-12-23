# 채용 공고 직군 분류와 마이페이지 추천

## 평가 범위

v004 공고를 학습 1,329건, 검증 285건, 테스트 285건으로 나눴다. 입력 JSONL의 `group` 값이 같은 공고는
한 분할에만 들어가며, `data/spark/jobs/train_roles.py`는 같은 `group`이 여러 분할에 걸치면 학습을 거부한다.
Spark ML에서 기술 129개의 등장 여부를 이진 벡터로 변환하고 다항 나이브 베이즈를 학습했다.
Django는 저장한 로그 사전확률과 조건부 로그확률로 직군별 점수를 계산한다.
테스트는 같은 모델의 Django 추론 함수를 사용했다.

| 분할 | 정확도 | Macro F1 | 예측 보류 |
|---|---:|---:|---:|
| 검증 | 78.60% | 73.63% | 0 |
| 테스트 | 80.00% (228/285) | 76.36% | 0 |

테스트 직군별 F1은 백엔드 82.40%, 프론트엔드 84.21%, 모바일 62.07%,
데이터 80.00%, AI 78.65%, DevOps 70.83%다.
테스트 285건 모두 제목 규칙 `title_rule_v003`으로 라벨을 생성했다.
이 수치는 공고 직군 분류와 규칙 라벨의 일치도를 나타낸다.
사용자 추천 만족도와 실제 취업 적합도는 별도 평가가 필요하다.
평가 데이터(v004)는 파이프라인 시연 데이터와 별개다. 현재 파이프라인 시연은 Wanted 실제 공고 160건
(`wekey_wanted_jobs_pipeline`)으로 하며, 합성 공고 1,003건은 Wanted 전환 전 Raw 수집·정제 검증에 사용했다.

## 모델 배포

- 모델 버전 `roles_v1`, UID `PipelineModel_76adcf201f67`
- SHA-256 `4f691ed1d8d3c8bab7e60ab0f8f1e9f19b0b012be400e8a6633c1066073f45b2`
- 원본 데이터, Spark 모델 및 추론 JSON은 Git과 이미지에 포함하지 않는다.
- 사용 및 공유 범위를 확인한 뒤 승인된 배포 경로로 JSON을 서버에 별도 전달한다.
- 기본 경로는 저장소의 `backend/role_model.json`이다. 외부 파일은 `WEKEY_ROLE_MODEL_PATH`에
  서버의 절대 경로를 지정한다. 컨테이너 `app` 사용자가 읽을 수 있는 일반 파일이어야 한다.
- 기본 Compose 파일과 운영에서 사용하는 모든 오버라이드 뒤에 `-f docker-compose.roles.yml`을 추가한다.
  운영 배포 시 셸 환경에 `WEKEY_ENABLE_ROLE_MODEL=1`을 전달하면 배포·복원 스크립트가 같은
  오버레이를 포함한다. 기본값 `0`은 기존 `dictionary` 동작을 유지한다.

운영 서버에서 최초 ML 배포 (승인된 모델 파일을 서버에 먼저 배치하고 SHA-256 확인):

```bash
git pull --ff-only origin master
export WEKEY_ENABLE_ROLE_MODEL=1
export WEKEY_ROLE_MODEL_PATH=/absolute/path/to/role_model.json
sha256sum "$WEKEY_ROLE_MODEL_PATH"
bash scripts/deploy.sh --no-pull
```

처음 한 번은 모델 지원이 들어간 배포 스크립트를 먼저 받아야 하므로 `git pull`을 직접 실행한 뒤 `--no-pull`로 배포한다.
팀의 실제 배포 브랜치가 `master`가 아니면 해당 브랜치로 조정한다. 모델을 활성화한 상태로 복원할 때도 같은 환경
변수를 전달한다. 모델 미배포 모드로 전환할 때는 `WEKEY_ENABLE_ROLE_MODEL=0`을 지정한다.
서버 모델은 Git 커밋에 포함하지 않는다.

로컬 Compose 예시

```bash
sha256sum backend/role_model.json
docker compose -f docker-compose.yml -f docker-compose.roles.yml config --quiet
docker compose -f docker-compose.yml -f docker-compose.roles.yml up -d --build backend
docker compose -f docker-compose.yml -f docker-compose.roles.yml exec -T backend python -c "import hashlib,pathlib,sys; sys.exit(hashlib.sha256(pathlib.Path('/app/role_model.json').read_bytes()).hexdigest() != '4f691ed1d8d3c8bab7e60ab0f8f1e9f19b0b012be400e8a6633c1066073f45b2')"
```

숙련도 2인 Python만 보유한 계정으로 `/api/v1/users/me/recommended-roles/` 응답의
`method`가 `spark_ml`이고 첫 직군이 `backend`인지 확인한다. 기술이 없으면 `empty`,
모델 파일이 없거나 입력 기술이 모두 어휘 밖이면 `dictionary`를 사용한다.
두 방식 모두 최대 3개 직군을 순서대로 반환한다. 모델 파일이 손상된 경우에는
HTTP 503, `ROLE_MODEL_UNAVAILABLE`로 응답하며 조용히 `dictionary`로 대체하지 않는다.
기존 평가 수치는 top-1 분류 정확도이며 top-3 추천 품질을 평가한 수치는 아니다.
파일 교체 시 `backend` 컨테이너를 재생성하고 다시 확인한다.

## 배치 운영

마이페이지 JSON과 Spark PipelineModel 디렉터리는 다른 산출물이다.
Wanted 공고 DAG `wekey_wanted_jobs_pipeline`의 Spark 추론에는 전체 모델 디렉터리를 별도로 제공하고
`JOB_ROLE_MODEL_PATH`(기본 `file:///opt/news-batch/model`)로 지정한다.
매칭 DAG `wekey_refresh_job_matches`는 최초 일시 정지 상태이며 매일 03시 KST로 설정했다.
Airflow 워커에서 `WEKEY_BACKEND_DIR`, `WEKEY_BACKEND_PYTHON`(Python 3.12 가상환경 실행 파일),
`WEKEY_DJANGO_SETTINGS_MODULE`, `WEKEY_SERVICE_POSTGRES_HOST`, `WEKEY_SERVICE_POSTGRES_PORT`,
`WEKEY_SERVICE_POSTGRES_DB`, `WEKEY_SERVICE_POSTGRES_USER`, `WEKEY_SERVICE_POSTGRES_PASSWORD`를 설정한다.
운영 Django 설정에 필요한 비밀값은 워커 환경에서 별도 주입한다.
기본 동작은 계산만 수행한다. `WEKEY_MATCH_SAVE=1`일 때만 저장한다.
격리 DB에서 `dag.test`로 확인했으며 실제 스케줄러 가동은 배포 후 확인한다.

운영 매칭 점수의 단일 저장 경로는 Django `refresh_all_job_matches`(`wekey_refresh_job_matches`)다.
기존 `jobs_pipeline_daily`와 `jobs_match_daily.py`는 수동 fixture 검증용이며
`wekey-sprint-service-pg` / `wekey_verify` 전용으로 유지한다. 운영 DAG는 해당 fixture
호스트 또는 DB로 실행하지 않는다. Wanted CSV 수집·정제·Spark ML(`wekey_wanted_jobs_pipeline`)과
공고 적재(`import_job_postings`)는 매칭과 별개의 파이프라인이며, 서비스 DB 적재가 완료된 이후 매칭 DAG를 실행한다.
회원별 계산 중에는 사용자 행을 잠그지 않고, 저장 단계에서만 프로필 변경 여부를 재확인해
원자적으로 upsert한다. 회원별 실패는 기록하고 이후 회원을 계속 처리하되, 실패가 하나라도
있으면 명령은 비정상 종료한다.

## 추천 직군 API 명세

- `GET /api/v1/users/me/recommended-roles/`
- 인증 및 승인된 회원이 필요하며 별도 요청 본문 없음
- 200 응답 `data`: `method`(`empty` | `dictionary` | `spark_ml`), `roles`(최대 3개, `slug`/`name`),
  `skills`(추천에 반영된 기술 이름 배열)
- 401 미인증, 403 미승인/권한 없음, 503 `ROLE_MODEL_UNAVAILABLE`(손상된 모델)
- 예시: `{"code":"SUCCESS","message":null,"data":{"method":"spark_ml","roles":[{"slug":"backend","name":"백엔드"}],"skills":["Python"]}}`
