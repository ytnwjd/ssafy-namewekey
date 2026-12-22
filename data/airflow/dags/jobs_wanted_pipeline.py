"""Wanted real-data jobs pipeline with an explicit service-import gate."""

import hashlib
import json
import os
import subprocess
import sys
from datetime import timedelta
from pathlib import Path

import pendulum
from airflow.decorators import dag, task
from airflow.exceptions import AirflowFailException
from airflow.operators.python import get_current_context


WORKSPACE = Path(os.getenv("WEKEY_WORKSPACE", "/opt/news-batch"))
DATASET_DIR = WORKSPACE / "data/datasets/jobs/raw/wanted"
JOBS = WORKSPACE / "data/spark/jobs"
HDFS = os.getenv("JOBS_HDFS_URI", "hdfs://namenode:8020")
NAMENODE_URL = os.getenv("JOBS_NAMENODE_URL", "http://namenode:9870")
HDFS_USER = os.getenv("JOBS_HDFS_USER", "hadoop")
MODEL_PATH = os.getenv("JOB_ROLE_MODEL_PATH", "file:///opt/news-batch/model")
MODEL_VERSION = os.getenv("JOB_ROLE_MODEL_VERSION", "roles_v1")


def spark_command(script, *args):
    return [
        "spark-submit", "--master", "local[2]",
        "--driver-memory", "1g",
        "--conf", "spark.ui.enabled=false",
        "--conf", "spark.sql.shuffle.partitions=4",
        "--conf", "spark.hadoop.dfs.replication=1",
        script, *args,
    ]


def validate_export_output(output, expected_count):
    """원문을 로그에 노출하지 않고 Export 계약을 검증한다."""
    source_ids = set()
    completed = False
    record_count = 0

    for line in output.splitlines():
        if line.startswith("JOB_RECORD="):
            if completed:
                raise AirflowFailException(
                    "Job record found after completion marker"
                )

            try:
                record = json.loads(
                    line.split("=", 1)[1]
                )
            except ValueError:
                raise AirflowFailException(
                    "Invalid export JSON"
                ) from None

            if not isinstance(record, dict):
                raise AirflowFailException(
                    "Invalid export record"
                )

            if (
                record.get("source") != "wanted"
                or record.get("data_origin") != "real"
                or record.get("dataset_purpose") != "demo"
                or record.get("service_import_approved") is not False
            ):
                raise AirflowFailException(
                    "Unexpected export dataset or approval"
                )

            source_id = record.get("source_id")

            if (
                not isinstance(source_id, str)
                or not source_id.strip()
                or source_id in source_ids
            ):
                raise AirflowFailException(
                    "Invalid or duplicate source_id"
                )

            source_ids.add(source_id)
            record_count += 1

        elif line.startswith("EXPORT_COMPLETE="):
            if completed:
                raise AirflowFailException(
                    "Duplicate export completion marker"
                )

            try:
                declared_count = int(
                    line.split("=", 1)[1]
                )
            except ValueError:
                raise AirflowFailException(
                    "Invalid export completion count"
                ) from None

            if declared_count != record_count:
                raise AirflowFailException(
                    "Export completion count mismatch"
                )

            completed = True

    if not completed:
        raise AirflowFailException(
            "Missing export completion marker"
        )

    if record_count <= 0 or record_count != expected_count:
        raise AirflowFailException(
            "Export input count mismatch"
        )

    return record_count


@dag(
    dag_id="wekey_wanted_jobs_pipeline",
    start_date=pendulum.datetime(2026, 12, 22, tz="Asia/Seoul"),
    schedule=None,
    catchup=False,
    max_active_runs=1,
    default_args={"retries": 0, "execution_timeout": timedelta(minutes=20)},
    tags=["wekey", "jobs", "wanted", "real", "spark", "ml"],
)
def wanted_jobs_pipeline():
    @task
    def validate_manifest():
        context = get_current_context()
        conf = context["dag_run"].conf or {}
        expected = conf.get("manifest_sha256") or os.getenv("JOBS_MANIFEST_SHA256")
        if not isinstance(expected, str) or len(expected) != 64:
            raise AirflowFailException("trusted Wanted manifest_sha256 is required")
        csv_path = DATASET_DIR / "wanted_jobs_merged_160.csv"
        manifest_path = DATASET_DIR / "manifest.json"
        if not csv_path.is_file() or not manifest_path.is_file():
            raise AirflowFailException("Wanted CSV or manifest is missing")
        digest = hashlib.sha256(manifest_path.read_bytes()).hexdigest()
        if digest != expected:
            raise AirflowFailException("Wanted manifest SHA256 mismatch")
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        if manifest.get("data_origin") != "real" or manifest.get("simulated_collection") is not False:
            raise AirflowFailException("Only real, non-simulated Wanted data is allowed")
        if manifest.get("service_import_approved") is not False:
            raise AirflowFailException("Service import approval must remain false")
        return {"csv": str(csv_path), "manifest": str(manifest_path), "manifest_sha256": digest}

    @task
    def collect_and_upload(inputs):
        context = get_current_context()
        run_key = hashlib.sha256(context["run_id"].encode()).hexdigest()[:16]
        output_root = Path("/tmp") / f"wekey-wanted-{run_key}"
        env = os.environ.copy()
        env["PYTHONPATH"] = str(WORKSPACE) + os.pathsep + env.get("PYTHONPATH", "")
        subprocess.run([
            sys.executable, "-m", "data.collector.collect_jobs_csv",
            "--input", inputs["csv"], "--manifest", inputs["manifest"],
            "--manifest-sha256", inputs["manifest_sha256"],
            "--dataset-version", "wanted_v001", "--dataset-purpose", "demo",
            "--output-root", str(output_root),
        ], env=env, check=True)
        manifest = next(output_root.rglob("collection_manifest.json"))
        subprocess.run([
            sys.executable, "-m", "data.collector.upload_jobs_raw",
            "--batch-dir", str(manifest.parent),
            "--manifest-sha256", hashlib.sha256(manifest.read_bytes()).hexdigest(),
            "--namenode-url", NAMENODE_URL, "--hdfs-user", HDFS_USER,
        ], env=env, check=True)
        collection = json.loads(manifest.read_text(encoding="utf-8"))
        reference_date = (context["dag_run"].conf or {}).get("reference_date", collection["collected_date"])
        root = f"{HDFS}/processed/jobs/source=wanted/collected_date={collection['collected_date']}/batch_id={collection['batch_id']}/reference_date={reference_date}"
        predicted = f"{HDFS}/predicted/jobs/source=wanted/collected_date={collection['collected_date']}/batch_id={collection['batch_id']}/reference_date={reference_date}"
        return {"raw": f"{HDFS}/raw/jobs/source=wanted/collected_date={collection['collected_date']}/batch_id={collection['batch_id']}/jobs.jsonl", "processed": root, "predicted": predicted, "batch_id": collection["batch_id"], "reference_date": reference_date, "input_count": collection["output"]["row_count"]}

    @task
    def process(inputs):
        subprocess.run(spark_command(str(JOBS / "jobs_process.py"), "--input", inputs["raw"], "--reference-date", inputs["reference_date"], "--save"), check=True)
        return inputs

    @task
    def predict(inputs):
        subprocess.run(spark_command(str(JOBS / "jobs_predict.py"), "--input", inputs["processed"], "--output", inputs["predicted"], "--model", MODEL_PATH, "--model-version", MODEL_VERSION), check=True)
        return inputs

    @task
    def export_and_verify(inputs):
        export = subprocess.run(
            spark_command(
                str(JOBS / "jobs_export.py"),
                "--mode", "export",
                "--input", inputs["predicted"],
            ),
            check=True,
            capture_output=True,
            text=True,
            encoding="utf-8",
        )

        count = validate_export_output(
            export.stdout,
            inputs["input_count"],
        )

        print(f"PREDICTION_PATH: {inputs['predicted']}")
        print(f"EXPORT_COMPLETE={count}")
        print("SERVICE_IMPORT_APPROVED: false")
        print("SERVICE_DB_IMPORT=SKIPPED")
        print("EXPORT_VERIFICATION=PASS")

        return {
            "prediction_path": inputs["predicted"],
            "export_count": count,
            "service_import_approved": False,
            "service_db_import": "skipped",
        }

    export_and_verify(
        predict(process(collect_and_upload(validate_manifest())))
    )


pipeline = wanted_jobs_pipeline()
