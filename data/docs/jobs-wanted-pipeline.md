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
