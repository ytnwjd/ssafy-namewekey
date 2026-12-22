"""합성 채용공고 전용 배치 파이프라인."""

import os
import subprocess
import sys
import tempfile
from datetime import timedelta
from pathlib import Path

import pendulum
from airflow.decorators import dag, task
from airflow.operators.python import get_current_context

JOBS = "/workspace/data/spark/jobs"

HDFS = "hdfs://namenode:8020"

WORKSPACE = Path(os.getenv("WEKEY_WORKSPACE", "/workspace"))
DATASET_DIR = WORKSPACE / "data/datasets/jobs"
NAMENODE_URL = os.getenv("JOBS_NAMENODE_URL", "http://namenode:9870")
HDFS_USER = os.getenv("JOBS_HDFS_USER", "hadoop")


MODEL_PATH = "file:///workspace/model"

MODEL_VERSION = os.getenv("JOB_ROLE_MODEL_VERSION", "roles_v1")


def spark_command(filename, *args):
    return [
        "spark-submit",
        "--master",
        "local[2]",
        "--driver-memory",
        "1g",
        "--conf",
        "spark.ui.enabled=false",
        "--conf",
        "spark.sql.shuffle.partitions=4",
        "--conf",
        "spark.hadoop.dfs.replication=1",
        "--conf",
        "spark.sql.session.timeZone=Asia/Seoul",
        filename,
        *args,
    ]


@dag(
    dag_id="wekey_synthetic_jobs_pipeline",
    start_date=pendulum.datetime(2026, 12, 19, tz="Asia/Seoul"),
    schedule=None,
    catchup=False,
    max_active_runs=1,
    default_args={
        "retries": 0,
        "execution_timeout": timedelta(minutes=10),
    },
    tags=["wekey", "jobs", "spark", "ml", "demo"],
)
def synthetic_jobs_pipeline():

    # 1. Manifest 검증 후 CSV 수집 및 HDFS 업로드
    @task
    def prepare_batch():
        import hashlib
        import json
        import re
        from datetime import date

        context = get_current_context()
        conf = context["dag_run"].conf or {}
        expected_sha = conf.get("manifest_sha256") or os.getenv("JOBS_MANIFEST_SHA256")
        if not isinstance(expected_sha, str) or not re.fullmatch(
            r"[0-9a-f]{64}", expected_sha
        ):
            raise ValueError("Set a trusted manifest_sha256 in DAG configuration")

        reference_date = date.fromisoformat(
            conf.get("reference_date", "2026-12-24")
        ).isoformat()
        manifest_path = DATASET_DIR / "manifest.json"
        csv_path = DATASET_DIR / "synthetic_jobs.csv"
        if not (Path("/workspace/model") / "role_model.json").is_file():
            raise RuntimeError("Model metadata not found")

        env = os.environ.copy()
        env["PYTHONPATH"] = str(WORKSPACE) + os.pathsep + env.get("PYTHONPATH", "")
        with tempfile.TemporaryDirectory(prefix="wekey-jobs-") as directory:
            subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "data.collector.collect_jobs_csv",
                    "--input",
                    str(csv_path),
                    "--manifest",
                    str(manifest_path),
                    "--manifest-sha256",
                    expected_sha,
                    "--dataset-version",
                    "presentation_v001",
                    "--dataset-purpose",
                    "demo",
                    "--output-root",
                    directory,
                ],
                env=env,
                check=True,
            )
            manifests = list(Path(directory).rglob("collection_manifest.json"))
            if len(manifests) != 1:
                raise RuntimeError("Expected exactly one collected batch")
            batch_manifest = manifests[0]
            manifest_bytes = batch_manifest.read_bytes()
            collection = json.loads(manifest_bytes)
            if collection.get("status") != "complete":
                raise RuntimeError("Incomplete collection")
            subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "data.collector.upload_jobs_raw",
                    "--batch-dir",
                    str(batch_manifest.parent),
                    "--manifest-sha256",
                    hashlib.sha256(manifest_bytes).hexdigest(),
                    "--namenode-url",
                    NAMENODE_URL,
                    "--hdfs-user",
                    HDFS_USER,
                ],
                env=env,
                check=True,
            )

        batch_id = collection["batch_id"]
        raw = (
            f"{HDFS}/raw/jobs/source=synthetic/"
            f"collected_date={collection['collected_date']}/"
            f"batch_id={batch_id}/jobs.jsonl"
        )
        run_key = hashlib.sha256(context["run_id"].encode()).hexdigest()[:16]
        root = f"{HDFS}/test/airflow/jobs/batch_id={batch_id}/run_id={run_key}"
        return {
            "raw": raw,
            "processed": f"{root}/processed",
            "predicted": f"{root}/predicted",
            "reference_date": reference_date,
            "batch_id": batch_id,
            "input_count": collection["output"]["row_count"],
        }

    # 2. Spark 정제 및 Parquet 저장
    @task
    def process_jobs(batch):
        code = """
import sys
from datetime import date
from pyspark.sql import SparkSession

from data.spark.jobs.jobs_synthetic import (
    read_jobs,
    transform_jobs,
    save_jobs,
)

spark = (
    SparkSession.builder
    .appName("wekey-airflow-normalization")
    .getOrCreate()
)

spark.sparkContext.setLogLevel("WARN")

try:
    raw = read_jobs(spark, sys.argv[1])

    jobs = transform_jobs(
        raw,
        date.fromisoformat(sys.argv[2]),
    ).cache()

    try:
        save_jobs(spark, jobs, sys.argv[3])
    finally:
        jobs.unpersist()

    print("AIRFLOW_NORMALIZATION_COMPLETE")

finally:
    spark.stop()
"""

        with tempfile.TemporaryDirectory() as directory:
            script = Path(directory) / "normalize.py"
            script.write_text(code, encoding="utf-8")

            subprocess.run(
                spark_command(
                    str(script),
                    batch["raw"],
                    batch["reference_date"],
                    batch["processed"],
                ),
                check=True,
            )

        return batch

    # 3. ML 추론
    @task
    def predict_jobs(batch):
        subprocess.run(
            spark_command(
                f"{JOBS}/jobs_predict.py",
                "--input",
                batch["processed"],
                "--output",
                batch["predicted"],
                "--model",
                MODEL_PATH,
                "--model-version",
                MODEL_VERSION,
            ),
            check=True,
        )

        return batch

    # 4. PostgreSQL 적재
    @task
    def load_jobs(batch):
        loader = f"{JOBS}/jobs_synthetic_db.py"

        with tempfile.TemporaryFile() as exported:
            subprocess.run(
                spark_command(
                    loader,
                    "--mode",
                    "export",
                    "--input",
                    batch["predicted"],
                ),
                stdout=exported,
                check=True,
            )

            exported.seek(0)

            result = subprocess.run(
                [
                    sys.executable,
                    loader,
                    "--mode",
                    "load",
                ],
                stdin=exported,
                stdout=subprocess.PIPE,
                text=True,
                check=True,
            )
            print(result.stdout, end="")
            sys.path.insert(0, str(WORKSPACE))
            from data.spark.jobs.jobs_load_counts import parse_load_counts

            counts = parse_load_counts(result.stdout, batch["input_count"])

        return {**batch, "load_counts": counts}

    # 5. 최종 적재 검증
    @task
    def verify_results(batch):
        sys.path.insert(0, str(WORKSPACE))
        from data.spark.jobs.jobs_synthetic_db import connect_demo_db

        with connect_demo_db() as conn, conn.cursor() as cur:
            cur.execute("SELECT current_database(), current_user")
            if cur.fetchone() != ("wekey_jobs_demo", "wekey_jobs"):
                raise RuntimeError("Unexpected database")
            cur.execute("""
                    SELECT COUNT(*), COUNT(DISTINCT source_id)
                    FROM job_posting WHERE source = 'synthetic'
                """)
            total, unique_jobs = cur.fetchone()
            cur.execute("""
                    SELECT COUNT(*)
                    FROM job_posting_skill js
                    JOIN job_posting j ON j.id = js.job_posting_id
                    WHERE j.source = 'synthetic'
                """)
            relations = cur.fetchone()[0]

        print("TOTAL_JOBS:", total)
        print("UNIQUE_JOBS:", unique_jobs)
        print("SKILL_RELATIONS:", relations)
        # 로더는 검토 대상과 게시일 미확인 공고를 제외한다.
        counts = batch["load_counts"]
        if (
            total <= 0
            or total != unique_jobs
            or total != counts["INSERTED_JOBS"] + counts["EXISTING_JOBS"]
            or relations != counts["EXPECTED_SKILL_RELATIONS"]
        ):
            raise RuntimeError("Unexpected demo database result")

        print("PREDICTION_PATH:", batch["predicted"])
        print("SERVICE_IMPORT_APPROVED: false")
        print("WEKEY_AIRFLOW_PIPELINE_COMPLETE")

    batch = prepare_batch()
    processed = process_jobs(batch)
    predicted = predict_jobs(processed)
    loaded = load_jobs(predicted)
    verify_results(loaded)


pipeline = synthetic_jobs_pipeline()
