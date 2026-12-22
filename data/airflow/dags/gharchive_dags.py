"""Hourly archive collection triggers one Spark run with the same UTC cutoff."""
import os
import subprocess
import sys
from datetime import timedelta
from pathlib import Path

import pendulum
from airflow.decorators import dag, task
from airflow.operators.python import get_current_context
from airflow.operators.trigger_dagrun import TriggerDagRunOperator

JOB = str(Path(__file__).with_name("gharchive_job.py"))
DEFAULTS = {"retries": 2, "retry_delay": timedelta(minutes=10)}
START = pendulum.datetime(2026, 12, 1, tz="UTC")


@dag(dag_id="gharchive_collect", schedule="15 * * * *", start_date=START,
     catchup=False, max_active_runs=1, is_paused_upon_creation=True, default_args=DEFAULTS)
def collector():
    @task(execution_timeout=timedelta(hours=4))
    def collect():
        ctx = get_current_context()
        end = ctx["dag_run"].conf.get("end") or (
            ctx["data_interval_end"].in_timezone("UTC").start_of("hour").subtract(hours=2).isoformat()
        )
        subprocess.run([sys.executable, JOB, "collect", end], check=True)
        return end

    cutoff = collect()
    trigger = TriggerDagRunOperator(
        task_id="launch_spark", trigger_dag_id="gharchive_spark",
        conf={"end": "{{ ti.xcom_pull(task_ids='collect') }}"},
    )
    cutoff >> trigger


@dag(dag_id="gharchive_spark", schedule=None, start_date=START, catchup=False,
     max_active_runs=1, is_paused_upon_creation=True, default_args=DEFAULTS)
def processor():
    @task(execution_timeout=timedelta(hours=3))
    def compute():
        end = get_current_context()["dag_run"].conf["end"]
        subprocess.run(["spark-submit", "--master", os.getenv("GH_MASTER", "local[2]"),
                        "--conf", "spark.sql.shuffle.partitions=16",
                        "--conf", "spark.hadoop.dfs.replication=1", JOB, "spark", end], check=True)

    compute()


gh_collect = collector()
gh_spark = processor()
