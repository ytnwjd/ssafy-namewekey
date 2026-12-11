
import os

import pendulum

from airflow import DAG
from airflow.operators.bash import BashOperator


SPARK_MASTER = os.environ.get(
    "NEWS_BATCH_SPARK_MASTER",
    "spark://spark-master:7077"
)

SPARK_JOB_PATH = "/opt/news-batch/jobs/verify_hdfs.py"


with DAG(
    dag_id="verify_hdfs_pipeline",
    description="Airflow Spark HDFS integration verification",
    start_date=pendulum.datetime(
        2026, 12, 9, tz="Asia/Seoul"
    ),
    schedule=None,
    catchup=False,
    max_active_runs=1,
    tags=["verification", "spark", "hdfs"],
) as dag:

    verify_spark_hdfs = BashOperator(
        task_id="verify_spark_hdfs",
        bash_command=(
            "spark-submit "
            f"--master {SPARK_MASTER} "
            "--deploy-mode client "
            "--driver-memory 512m "
            "--executor-memory 1g "
            "--total-executor-cores 2 "
            "--conf spark.driver.host=airflow-scheduler "
            "--conf spark.driver.bindAddress=0.0.0.0 "
            "--conf spark.hadoop.dfs.replication=1 "
            f"{SPARK_JOB_PATH}"
        ),
    )
