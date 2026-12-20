# 채용 공고 직군 분류와 마이페이지 추천

## 평가 범위

v004 공고를 그룹 기준으로 분리했다. 학습 1,329건, 검증 285건, 테스트 285건이다.
Spark ML에서 기술 129개의 등장 여부를 이진 벡터로 변환하고 다항 나이브 베이즈를 학습했다.
Django는 저장한 로그 사전확률과 조건부 로그확률로 직군별 점수를 계산한다.
테스트는 같은 모델의 Django 추론 함수를 사용했다.

| 분할 | 정확도 | Macro F1 | 예측 보류 |
|---|---:|---:|---:|
| 검증 | 78.60% | 73.63% | 0 |
| 테스트 | 80.00% (228/285) | 76.36% | 0 |

테스트 직군별 F1은 백엔드 82.40%, 프론트엔드 84.21%, 모바일 62.07%,
데이터 80.00%, AI 78.65%, DevOps 70.83%다.
테스트 285건 모두 제목 규칙 title_rule_v003으로 라벨을 생성했다.
이 수치는 공고 직군 분류와 규칙 라벨의 일치도를 나타낸다.
사용자 추천 만족도와 실제 취업 적합도는 별도 평가가 필요하다.
합성 공고 1,003건은 파이프라인 시연용이다.

## 모델 배포

- 모델 버전 roles_v1, UID PipelineModel_76adcf201f67
- SHA-256 4f691ed1d8d3c8bab7e60ab0f8f1e9f19b0b012be400e8a6633c1066073f45b2
- 원본 데이터, Spark 모델 및 추론 JSON은 Git과 이미지에 포함하지 않는다.
- 사용 및 공유 범위를 확인한 뒤 승인된 배포 경로로 JSON을 서버에 별도 전달한다.
- 기본 경로는 저장소의 backend/role_model.json이다. 외부 파일은 WEKEY_ROLE_MODEL_PATH에
  서버의 절대 경로를 지정한다. 컨테이너 app 사용자가 읽을 수 있는 일반 파일이어야 한다.
- 기본 Compose 파일과 운영에서 사용하는 모든 오버라이드 뒤에 -f docker-compose.roles.yml을 추가한다.
  기존 배포 스크립트에서 해당 파일을 자동으로 적용하지 않는다.

로컬 Compose 예시

```bash
sha256sum backend/role_model.json
docker compose -f docker-compose.yml -f docker-compose.roles.yml config --quiet
docker compose -f docker-compose.yml -f docker-compose.roles.yml up -d --build backend
docker compose -f docker-compose.yml -f docker-compose.roles.yml exec -T backend python -c "import hashlib,pathlib,sys; sys.exit(hashlib.sha256(pathlib.Path('/app/role_model.json').read_bytes()).hexdigest() != '4f691ed1d8d3c8bab7e60ab0f8f1e9f19b0b012be400e8a6633c1066073f45b2')"
```

숙련도 2인 Python만 보유한 계정으로 /api/v1/users/me/recommended-roles/ 응답의
method가 spark_ml이고 첫 직군이 backend인지 확인한다. 기술이 없으면 empty,
모델 파일이 없거나 입력 기술이 모두 어휘 밖이면 dictionary를 사용한다.
파일 교체 시 backend 컨테이너를 재생성하고 다시 확인한다.

## 배치 운영

마이페이지 JSON과 Spark PipelineModel 디렉터리는 다른 산출물이다.
합성 공고 DAG의 Spark 추론에는 전체 모델 디렉터리를 /workspace/model에 별도 제공한다.
매칭 DAG wekey_refresh_job_matches는 최초 일시 정지 상태이며 매일 03시 KST로 설정했다.
Airflow 워커에서 WEKEY_BACKEND_DIR, WEKEY_BACKEND_PYTHON(Python 3.12 가상환경 실행 파일),
WEKEY_DJANGO_SETTINGS_MODULE, WEKEY_SERVICE_POSTGRES_HOST, WEKEY_SERVICE_POSTGRES_PORT,
WEKEY_SERVICE_POSTGRES_DB, WEKEY_SERVICE_POSTGRES_USER, WEKEY_SERVICE_POSTGRES_PASSWORD를 설정한다.
운영 Django 설정에 필요한 비밀값은 워커 환경에서 별도 주입한다.
기본 동작은 계산만 수행한다. WEKEY_MATCH_SAVE=1일 때만 저장한다.
격리 DB에서 dag.test로 확인했으며 실제 스케줄러 가동은 배포 후 확인한다.
