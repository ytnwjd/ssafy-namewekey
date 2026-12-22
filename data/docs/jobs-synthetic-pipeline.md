# Synthetic jobs demo DAG

Trigger `wekey_synthetic_jobs_pipeline` with the trusted manifest SHA256.
Check `sha256sum data/datasets/jobs/manifest.json` against the reviewed value.

```json
{"manifest_sha256":"0f57db39bf9d6fc0238c5e64e97c26e33544b5958e542211e7d139f4a86259ab","reference_date":"2026-12-24"}
```

Alternatively set `JOBS_MANIFEST_SHA256` in the Airflow environment.
This isolated demo DB is reserved for this dataset only. Other synthetic rows
or mismatched skill relations cause validation failure; no rows are deleted.
Existing nonempty roles and existing skill relations are preserved. A changed
model or skill dictionary may require a separate reconciliation procedure.
Initial reference result: 1003 inputs, 991 jobs, 12 skipped, 2272 relations.
On replay, inserted counts may be zero; expected relation count remains 2272.
Each collection currently creates a timestamped HDFS batch. Automatic retries
are disabled. Manual reruns may accumulate raw batches; do not delete or
reuse them without an explicit verified retention/reuse policy.
Service import is not approved by this DAG.
