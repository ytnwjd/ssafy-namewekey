import os

import pendulum

from airflow import DAG
from airflow.operators.python import PythonOperator

from datetime import timedelta


def run_collection(**context):

    from collector.collect_jobs import collect_and_save

    collected_date = (
        context["data_interval_end"]
        .in_timezone("Asia/Seoul")
        .to_date_string()
    )

    return collect_and_save(collected_date)


JOBS_SOURCE = os.environ.get(
    "JOBS_SOURCE",
    "fixture",
)


with DAG(
    dag_id="jobs_collect_daily",

    description="채용 공고 수집 및 HDFS 원본 저장",

    start_date=pendulum.datetime(
        2026, 12, 10,
        tz="Asia/Seoul",
    ),

    schedule=(
        None
        if JOBS_SOURCE == "fixture"
        else "0 6 * * *"
    ),

    catchup=False,

    max_active_runs=1,

    default_args={
        "owner": "data",
        "retries": 2,
        "retry_delay": timedelta(minutes=5),
    },

    tags=[
        "jobs",
        "collector",
        "hdfs",
    ],

) as dag:

    collect_jobs = PythonOperator(
        task_id="collect_jobs",
        python_callable=run_collection,
    )
