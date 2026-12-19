"""매일 KST 스케줄 구간의 종료 시각을 기준으로 관련 뉴스를 갱신한다."""

import subprocess
import sys
from datetime import timedelta, timezone

import pendulum
from airflow.decorators import dag, task
from airflow.operators.python import get_current_context

UTC = timezone(timedelta(0))


@dag(
    dag_id="related_news",
    schedule="0 2 * * *",
    start_date=pendulum.datetime(2026, 12, 4, 2, tz="Asia/Seoul"),
    catchup=False,
    max_active_runs=1,
    default_args={"retries": 2, "retry_delay": timedelta(minutes=5)},
)
def related_news():
    @task
    def refresh():
        as_of = get_current_context()["data_interval_end"].astimezone(UTC)
        subprocess.run(
            [
                sys.executable, "-m", "recommendation.refresh_related_news",
                "--as-of", as_of.strftime("%Y-%m-%dT%H:%M:%SZ"),
            ],
            check=True,
        )

    refresh()


dag = related_news()
