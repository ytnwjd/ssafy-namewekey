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

BATCH_ID = "20261219T084406Z"
REFERENCE_DATE = "2026-12-24"

RAW_PATH = (
    f"{HDFS}/raw/jobs/source=synthetic/"
    f"collected_date=2026-12-19/"
    f"batch_id={BATCH_ID}/jobs.jsonl"
)

MODEL_PATH = "file:///workspace/model"

MODEL_VERSION = os.getenv("JOB_ROLE_MODEL_VERSION", "roles_v1")


def spark_command(filename, *args):
    return [
        "spark-submit",
        "--master", "local[2]",
        "--driver-memory", "1g",
        "--conf", "spark.ui.enabled=false",
        "--conf", "spark.sql.shuffle.partitions=4",
        "--conf", "spark.hadoop.dfs.replication=1",
        "--conf", "spark.sql.session.timeZone=Asia/Seoul",
        filename,
        *args,
    ]


@dag(
    dag_id="wekey_synthetic_jobs_pipeline",
    start_date=pendulum.datetime(
        2026, 12, 19, tz="Asia/Seoul"
    ),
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

    # 1. 배치 실행 정보 구성
    @task
    def prepare_batch():
        import hashlib

        context = get_current_context()

        run_id = context["run_id"]

        run_key = hashlib.sha256(
            run_id.encode()
        ).hexdigest()[:16]

        root = (
            f"{HDFS}/test/airflow/jobs/"
            f"batch_id={BATCH_ID}/"
            f"run_id={run_key}"
        )

        if not Path("/workspace/model/metadata").is_dir():
            raise RuntimeError("Model not found")

        return {
            "raw": RAW_PATH,
            "processed": f"{root}/processed",
            "predicted": f"{root}/predicted",
            "reference_date": REFERENCE_DATE,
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
                "--input", batch["processed"],
                "--output", batch["predicted"],
                "--model", MODEL_PATH,
                "--model-version", MODEL_VERSION,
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
                    "--mode", "export",
                    "--input", batch["predicted"],
                ),
                stdout=exported,
                check=True,
            )

            exported.seek(0)

            subprocess.run(
                [
                    sys.executable,
                    loader,
                    "--mode", "load",
                ],
                stdin=exported,
                check=True,
            )

        return batch

    # 5. 최종 적재 검증
    @task
    def verify_results(batch):
        import psycopg

        with psycopg.connect(
            host="127.0.0.1",
            port=5432,
            dbname="wekey_jobs_demo",
            user="wekey_jobs",
            password=os.environ["POSTGRES_PASSWORD"],
            connect_timeout=10,
        ) as conn:

            with conn.cursor() as cur:
                cur.execute("""
                    SELECT
                        COUNT(*),
                        COUNT(DISTINCT source_id)
                    FROM job_posting
                    WHERE source = 'synthetic'
                """)

                total, unique_jobs = cur.fetchone()

                cur.execute("""
                    SELECT COUNT(*)
                    FROM job_posting_skill js
                    JOIN job_posting j
                        ON j.id = js.job_posting_id
                    WHERE j.source = 'synthetic'
                """)

                relations = cur.fetchone()[0]

                print("TOTAL_JOBS:", total)
                print("UNIQUE_JOBS:", unique_jobs)
                print("SKILL_RELATIONS:", relations)

                if (
                    total != 991
                    or unique_jobs != 991
                    or relations != 2272
                ):
                    raise RuntimeError(
                        "Unexpected demo database result"
                    )

        print("PREDICTION_PATH:", batch["predicted"])
        print("SERVICE_IMPORT_APPROVED: false")
        print("WEKEY_AIRFLOW_PIPELINE_COMPLETE")

    batch = prepare_batch()
    processed = process_jobs(batch)
    predicted = predict_jobs(processed)
    loaded = load_jobs(predicted)
    verify_results(loaded)


pipeline = synthetic_jobs_pipeline()
