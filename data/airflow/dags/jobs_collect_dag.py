import os

import pendulum

from airflow import DAG
from airflow.operators.python import PythonOperator

from datetime import timedelta, date
from airflow.exceptions import AirflowFailException


def run_collection(**context):

    from collector.collect_jobs import collect_and_save

    # 1. 상위 DAG 또는 수동 실행에서 전달한 설정 조회
    conf = context["dag_run"].conf or {}

    collected_date = conf.get("run_date")

    # 2. 전달받은 날짜가 없으면 스케줄 기준 날짜 사용
    if collected_date is None:

        collected_date = (
            context["data_interval_end"]
            .in_timezone("Asia/Seoul")
            .to_date_string()
        )

    # 3. 날짜 형식 및 유효성 검증
    try:

        parsed_date = date.fromisoformat(collected_date)

        if parsed_date.isoformat() != collected_date:
            raise ValueError("Invalid date format")

    except (ValueError, TypeError) as exc:

        raise AirflowFailException(
            "run_date must be YYYY-MM-DD"
        ) from exc

    # 4. 실제 수집 기준 날짜 출력
    print(
        f"COLLECTION_RUN_DATE: {collected_date}",
        flush=True,
    )

    # 5. 채용 공고 수집 및 HDFS 저장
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
