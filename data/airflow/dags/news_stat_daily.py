"""Run the daily news batch for the preceding KST civil day."""

import logging
import os
import subprocess
import sys
from datetime import timedelta
from subprocess import CalledProcessError

import pendulum
from airflow.decorators import dag, task
from airflow.exceptions import AirflowFailException
from airflow.hooks.subprocess import SubprocessHook
from airflow.operators.python import get_current_context

from news_daily_db import SEOUL, input_counts, utc_iso, window

LOG = logging.getLogger(__name__)


@dag(
    dag_id="news_stat_daily",
    schedule="0 1 * * *",
    start_date=pendulum.datetime(2026, 11, 26, 1, tz="Asia/Seoul"),
    catchup=False,
    max_active_runs=1,
    dagrun_timeout=timedelta(minutes=60),
    default_args={
        "retries": 2,
        "retry_delay": timedelta(minutes=5),
        "retry_exponential_backoff": False,
    },
)
def daily_news():
    @task
    def check_input():
        context = get_current_context()
        run = context["dag_run"]
        if run.run_type == "manual":
            stat_date = (run.conf or {}).get("stat_date")
            if not isinstance(stat_date, str):
                raise AirflowFailException("Manual runs require a KST stat_date (YYYY-MM-DD)")
        else:
            execution_date = context["data_interval_end"].astimezone(SEOUL).date()
            stat_date = (execution_date - timedelta(days=1)).isoformat()

        try:
            start, end = window(stat_date)
        except (ValueError, OverflowError) as exc:
            raise AirflowFailException(str(exc)) from exc
        LOG.info("stat_date=%s start=%s end=%s", stat_date, start, end)
        LOG.info("input_articles=%s input_company_pairs=%s input_companies=%s", *input_counts(stat_date))
        return {"stat_date": stat_date, "start": utc_iso(start), "end": utc_iso(end)}

    @task
    def aggregate_and_save(batch):
        # This task succeeds only after the date transaction commits.
        hook = SubprocessHook()
        try:
            result = hook.run_command(
                command=[
                    "spark-submit", "--master", os.environ["NEWS_BATCH_SPARK_MASTER"],
                    "--deploy-mode", "client",
                    "--conf", "spark.driver.host=airflow-scheduler",
                    "--conf", "spark.driver.bindAddress=0.0.0.0",
                    "--conf", "spark.ui.enabled=false",
                    "--conf", "spark.cores.max=2",
                    "--conf", "spark.sql.shuffle.partitions=8",
                    "--jars", "/opt/airflow/jdbc/postgresql.jar",
                    "/opt/news-batch/jobs/news_daily.py",
                    "--run-date", batch["stat_date"], "--start", batch["start"], "--end", batch["end"],
                ],
                env=os.environ.copy(),
            )
        except BaseException:
            hook.send_sigterm()
            raise
        if result.exit_code:
            raise CalledProcessError(result.exit_code, "spark-submit")

    @task
    def report(batch):
        subprocess.run(
            [sys.executable, "-m", "report.daily_report", "--run-date", batch["stat_date"]],
            check=True,
        )

    batch = check_input()
    aggregate_and_save(batch) >> report(batch)


daily_news()
