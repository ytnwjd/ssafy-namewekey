# Wanted 실제 채용 공고 DAG

## 입력

`wekey_wanted_jobs_pipeline`은 신뢰할 수 있는 Wanted Manifest의 SHA256을 받아 실행한다.
DAG Run conf의 `manifest_sha256`을 먼저 읽고, 없으면 환경변수 `JOBS_MANIFEST_SHA256`을 쓴다.
둘 다 없거나 64자가 아니면 첫 태스크에서 실패한다.

검토를 마친 Manifest는 `data/datasets/jobs/raw/wanted/manifest.json`이고 SHA256은
`22a96390226fd3bd334258d143ba11373bd60d9a00b29d2d162fd02e5d7d8ed7`이다.

DAG는 컨테이너 안의 `${WEKEY_WORKSPACE:-/opt/news-batch}/data/datasets/jobs/raw/wanted/`에서
`wanted_jobs_merged_160.csv`와 `manifest.json`을 읽는다. 원본 CSV는 Git에 포함하지 않고,
기본 `docker-compose-batch.yml`은 이 경로를 마운트하지 않으므로 실행 환경에서 따로 제공한다.

실제(`data_origin=real`)이며 시뮬레이션이 아닌 Wanted 데이터만 받는다.
`service_import_approved`는 반드시 `false`여야 한다.

## 실행

`data/`에서 실행한다. `reference_date`는 선택 값이며 생략하면 수집일을 쓴다.

```bash
B="docker compose -f docker-compose-batch.yml exec airflow-scheduler"
$B airflow dags unpause wekey_wanted_jobs_pipeline
$B airflow dags trigger wekey_wanted_jobs_pipeline \
  --conf '{"manifest_sha256": "22a96390226fd3bd334258d143ba11373bd60d9a00b29d2d162fd02e5d7d8ed7", "reference_date": "2026-12-22"}'
$B airflow dags list-runs -d wekey_wanted_jobs_pipeline
```

## 파이프라인

1. `validate_manifest`
2. `collect_and_upload`
3. `process`
4. `predict`
5. `export_and_verify`

마지막 태스크는 JSON 레코드, 데이터셋 식별 정보, `source_id` 중복 여부,
완료 마커, 입력·출력 건수를 검증한다.

Export가 유효하면 서비스 DB에 적재하지 않고 성공으로 끝난다.
원본 공고 레코드는 Airflow 태스크 로그에 출력하지 않는다.

검토한 배치의 기대 완료 로그는 다음과 같다.

```text
PREDICTION_PATH: <HDFS prediction path>
EXPORT_COMPLETE=160
SERVICE_IMPORT_APPROVED: false
SERVICE_DB_IMPORT=SKIPPED
EXPORT_VERIFICATION=PASS
```

## 기준 검증 결과

기준일: `2026-12-22`.

| 항목 | 건수 |
| --- | ---: |
| Raw 레코드 | 160 |
| 정제 레코드 | 160 |
| 예측 레코드 | 160 |
| 직군 예측 | 144 |
| 특징 부족 | 16 |
| 예측 오류 | 0 |
| 공고 적재 허용 | 160 |
| 공고 적재 제외 | 0 |
| 기술 검토 필요 | 117 |
| 정규화 검토 필요 | 69 |
| 검토 필요 | 160 |
| 검증된 기술 관계 | 149 |

예측 커버리지는 90%이며 분류 정확도가 아니다.
검토 분류는 서로 겹칠 수 있다.

위 수치는 기준 배치의 결과이며 DAG에 고정한 기대값이 아니다.
수정된 마지막 태스크는 계약 수준에서 검증했고,
Airflow 전체 재실행은 아직 하지 않았다.

## Export와 DB 적재

로그에 찍힌 예측 경로로 `jobs_export.txt`를 내보낸다.
대응하는 `role_model.json`과 `SHA256SUMS.txt`를 함께 보관한다.

### 격리 검증

격리 적재 경로는 전용 PostgreSQL DB `wekey_jobs_demo`, 사용자 `wekey_jobs`를 쓰고,
dry-run과 save 모두 `--isolated`를 지정해야 한다.

이 경로는 누락된 공고 등록일과 경력 유형을 NULL로 두고
마감된 공고도 포함한다.

### 운영 적재

운영 적재는 `--isolated` 없이 실행하며 다음 정책을 따른다.
전체 정책 표는 [deploy.md 5-1. 운영 적재 정책](../../docs/deploy.md#5-1-운영-적재-정책)에 있다.

등록일이 없으면 적재 시각을 쓰고, 경력 조건은 가능하면 원문에서 추출하며
추출하지 못하면 경력 무관으로 둔다.
상시 채용이 아니면서 마감일이 지난 공고와
`posting_review_required`로 표시된 공고는 제외한다.

기존 합성 공고는 `--replace-synthetic`을 명시한 경우에만 교체한다.

DAG는 서비스 DB에 자동으로 적재하지 않는다.
`service_import_approved=false`는 바꾸지 않는다.

수동 운영 적재는 데이터 이용 권한과 운영 승인을 확인한 뒤에만 한다.
`--save`를 붙이기 전에 dry-run을 먼저 실행한다.

격리 검증, 운영 적재, 매칭 점수 재계산 절차는
[deploy.md 채용 공고 적재 (Wanted 실제 데이터)](../../docs/deploy.md#채용-공고-적재-wanted-실제-데이터)를 따른다.

DAG는 Wanted 전용 경로와 `max_active_runs=1`을 쓴다.
기존 합성 DB 행이나 HDFS 데이터는 삭제하지 않는다.
