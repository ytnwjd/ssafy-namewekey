"""기업 뉴스 수집 DAG: 네이버 뉴스 · RSS 수집 -> HDFS /raw/news 원본 -> Kafka news.raw.

실제 일은 producer.news_batch.run_news_batch가 한다 (data/ 공통 코드).
DB 저장은 Kafka를 읽는 Flink Job이 맡는다.

- 기본 10분마다 (NEWS_COLLECT_SCHEDULE로 바꿈, "none"이면 수동 실행만)
- HDFS 파일 이름은 실행 구간 끝 시각이라, 재시도하면 다시 수집하지 않고 그 원본을 그대로 다시 보낸다
  (전송은 at-least-once, 중복은 Flink Sink의 URL upsert가 흡수한다)
- 운영 서버의 news-collector(DB 직접 저장)와 같은 네이버 키로 함께 켜면 호출량이 두 배가 된다
"""

import os
from datetime import timedelta

import pendulum
from airflow.operators.python import PythonOperator

from airflow import DAG

# 수집기는 config/*.yaml을 data/ 기준 상대 경로로 읽는다
DATA_DIR = os.environ.get("NEWS_BATCH_DATA_DIR", "/opt/news-batch/data")


def collect_news(**context):
    from dataclasses import asdict

    from producer.news_batch import run_news_batch

    os.chdir(DATA_DIR)  # 태스크마다 따로 뜨는 프로세스라 다른 DAG에 영향이 없다

    run_at = context["data_interval_end"]
    print(f"NEWS_COLLECT_RUN_AT: {run_at.in_timezone('Asia/Seoul').isoformat()}", flush=True)

    # XCom에 남는 요약 (수집원별 건수 · 오류, HDFS 경로, 전송 건수)
    return asdict(run_news_batch(run_at))


def collect_schedule():
    value = os.environ.get("NEWS_COLLECT_SCHEDULE", "*/10 * * * *").strip()
    return None if value.lower() in ("", "none") else value


with DAG(
    dag_id="news_collect",
    description="기업 뉴스 수집 · HDFS 원본 저장 · Kafka news.raw 발행",
    start_date=pendulum.datetime(2026, 12, 21, tz="Asia/Seoul"),
    schedule=collect_schedule(),
    catchup=False,
    max_active_runs=1,
    dagrun_timeout=timedelta(minutes=30),
    default_args={
        "owner": "data",
        "retries": 2,
        "retry_delay": timedelta(minutes=2),
        "execution_timeout": timedelta(minutes=8),
    },
    tags=["news", "collector", "hdfs", "kafka"],
) as dag:
    PythonOperator(
        task_id="collect_news",
        python_callable=collect_news,
    )
