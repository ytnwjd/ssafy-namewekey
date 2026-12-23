# Wanted real jobs DAG

## Input

Trigger `wekey_wanted_jobs_pipeline` with the trusted Wanted manifest SHA256.

The reviewed manifest is `data/datasets/jobs/raw/wanted/manifest.json`
with SHA256
`22a96390226fd3bd334258d143ba11373bd60d9a00b29d2d162fd02e5d7d8ed7`.

Only real, non-simulated Wanted data is accepted.
`service_import_approved` must remain false.

## Pipeline

1. `validate_manifest`
2. `collect_and_upload`
3. `process`
4. `predict`
5. `export_and_verify`

The final task validates JSON records, dataset identity, unique source IDs,
the completion marker, and input/output counts.

A valid export completes successfully without importing into the service DB.
Raw job records are not printed to the Airflow task log.

Expected completion log for the reviewed batch:

```text
PREDICTION_PATH: <HDFS prediction path>
EXPORT_COMPLETE=160
SERVICE_IMPORT_APPROVED: false
SERVICE_DB_IMPORT=SKIPPED
EXPORT_VERIFICATION=PASS
```

## Reference verification results

Reference date: `2026-12-22`.

| Metric | Count |
| --- | ---: |
| Raw records | 160 |
| Processed records | 160 |
| Prediction records | 160 |
| Predicted roles | 144 |
| Insufficient features | 16 |
| Prediction errors | 0 |
| Posting import allowed | 160 |
| Posting import excluded | 0 |
| Technical review required | 117 |
| Normalization review required | 69 |
| Review required | 160 |
| Verified skill relations | 149 |

Prediction coverage is 90%. This is not classification accuracy.
The review categories may overlap.

These are reference batch results, not hardcoded DAG expectations.
The updated final task has contract-level verification;
a complete Airflow rerun has not been performed.

## Export and database import

Use the logged prediction path to export `jobs_export.txt`.
Keep the matching `role_model.json` and `SHA256SUMS.txt`.

### Isolated verification

The isolated import path requires the dedicated PostgreSQL
database `wekey_jobs_demo`, user `wekey_jobs`, and
`--isolated` for both dry-run and save.

This path preserves missing posting dates and career types
as NULL and includes expired postings.

### Operational import

The operational import path uses the existing MR !123 policy
without the `--isolated` option.

It uses the import time for missing posting dates, extracts
career conditions from the original text when possible,
and falls back to unrestricted career requirements.
Expired non-always-open postings and postings marked
`posting_review_required` are excluded.

Existing synthetic postings are replaced only when
`--replace-synthetic` is explicitly specified.

The DAG does not automatically import into the service DB.
`service_import_approved=false` remains unchanged.

Manual operational import is available only after data-use
rights and operational approval have been confirmed.
Run a dry-run before adding `--save`.

See `docs/deploy.md`, sections 2-4 for isolated verification
and section 5 for operational import and match recalculation.

The DAG uses Wanted-only paths and max_active_runs=1.
It does not delete existing synthetic database rows or HDFS data.

## 선택 기술 조건

- required_skill_candidates, preferred_skill_candidates는 독립 조건(AND)이다.
- alternative_skill_groups는 {"skills": ["java", "kotlin"], "is_required": true} 형식의 배열이다.
  같은 그룹의 하나 이상을 보유하면 충족하고, 점수에는 최고 숙련도만 반영한다.
- 자동 처리 범위는 전체 표현을 등록된 기술 별칭으로 확정할 수 있는 명시적 OR 및 택1,
  서로 겹치지 않는 그룹이다. 중첩/중복 그룹, 불명확한 범위,
  미등록 별칭, 부정 조건은 기존 검토 정책대로 행 전체를 보류한다.
- 그룹 구성원은 모두 기술 검색 대상이다. 필수 충족률에서 그룹은 한 조건이다.
  부족 그룹은 missing_skill_slugs에 정렬상 첫 기술을 학습 후보로 보내고
  alternative_skill_groups를 통해 UI에 전체 선택지를 표시한다.
- Spark 정제 및 추론을 다시 실행한 후 새 export를 검증한다.
  service_import_approved=false와 원본 이용 권한 정책은 그대로 유지한다.
- Django migrate를 먼저 실행한다. 기존 공고 기술 갱신은 기본 적재에서 수행하지 않는다.
  승인된 Wanted 배치에 한해 import_job_postings ... --source wanted --refresh-wanted-skills
  옵션을 사용한다. 먼저 --save 없이 dry-run을 수행한다.
  변경된 기술 관계만 교체하고 공고 ID와 스크랩은 유지한다.
  변경된 공고의 캐시 매칭 점수를 삭제하므로 저장 후 refresh_all_job_matches를 재실행한다.
  스케줄 및 프로필 쓰기를 중단한 유지보수 시간에 실행하고 운영 DB 백업을 먼저 확인한다.
  기존 검토 대상 공고는 기술 관계와 캐시를 보존하고 skills_refresh_skipped_review로 집계한다.
  갱신 검증은 입력의 적재 대상 공고만 비교하며, 입력에 없는 기존 공고는 보존한다.
  --expect-relations는 검토 대상의 보존 관계를 포함한 입력 대상의 최종 관계 수다.
  명시적 비검토 상태와 그룹 계약이 없는 변경은 계속 거부한다.
- Spark 직접 demo loader는 기존 공고의 관계가 다르면 실패한다. 신규 격리 DB를 사용하거나
  Django 격리 importer의 명시적 갱신 옵션을 사용한다.
