"""채용 공고 Spark 정제 작업을 실행한다."""

import os

from datetime import date, timedelta
from subprocess import CalledProcessError

import pendulum

from airflow.decorators import dag, task
from airflow.exceptions import AirflowFailException
from airflow.hooks.subprocess import SubprocessHook
from airflow.operators.python import get_current_context


@dag(
    dag_id="jobs_process_daily",

    schedule=None,

    start_date=pendulum.datetime(
        2026, 12, 10,
        tz="Asia/Seoul",
    ),

    catchup=False,

    max_active_runs=1,

    dagrun_timeout=timedelta(minutes=60),

    default_args={
        "retries": 2,
        "retry_delay": timedelta(minutes=5),
    },

    tags=["jobs", "spark", "hdfs"],
)
def daily_jobs():

    @task
    def check_input():

        context = get_current_context()

        run = context["dag_run"]

        conf = run.conf or {}

        run_date = conf.get("run_date")

        if run_date is None:
            run_date = (
                context["data_interval_end"]
                .in_timezone("Asia/Seoul")
                .to_date_string()
            )

        try:
            if date.fromisoformat(run_date).isoformat() != run_date:
                raise ValueError("Invalid date format")

        except (ValueError, TypeError) as exc:
            raise AirflowFailException(
                "run_date must be YYYY-MM-DD"
            ) from exc

        source = os.environ.get(
            "JOBS_SOURCE",
            "fixture",
        )

        if source not in ("fixture", "work24"):
            raise AirflowFailException(
                f"Unsupported source: {source}"
            )

        return {
            "run_date": run_date,
            "source": source,
        }

    @task
    def process_jobs(batch):

        hook = SubprocessHook()

        try:

            result = hook.run_command(
                command=[
                    "spark-submit",

                    "--master",
                    os.environ["NEWS_BATCH_SPARK_MASTER"],

                    "--deploy-mode",
                    "client",

                    "--driver-memory",
                    "512m",

                    "--executor-memory",
                    "1g",

                    "--total-executor-cores",
                    "2",

                    "--conf",
                    "spark.driver.host=airflow-scheduler",

                    "--conf",
                    "spark.driver.bindAddress=0.0.0.0",

                    "--conf",
                    "spark.ui.enabled=false",

                    "--conf",
                    "spark.sql.shuffle.partitions=8",

                    "--conf",
                    "spark.hadoop.dfs.replication=1",

                    "/opt/news-batch/jobs/jobs_daily.py",

                    "--run-date",
                    batch["run_date"],

                    "--source",
                    batch["source"],
                ],

                env=os.environ.copy(),
            )

        except BaseException:
            hook.send_sigterm()
            raise

        if result.exit_code:
            raise CalledProcessError(
                result.exit_code,
                "spark-submit",
            )

    batch = check_input()

    process_jobs(batch)


daily_jobs()
