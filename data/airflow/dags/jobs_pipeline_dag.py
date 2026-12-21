"""격리된 fixture DB 전용 검증 DAG. 운영 매칭은 wekey_refresh_job_matches에서 저장한다."""

import os

from datetime import date, timedelta
from subprocess import CalledProcessError

import pendulum

from airflow.decorators import dag, task
from airflow.exceptions import AirflowFailException
from airflow.hooks.subprocess import SubprocessHook
from airflow.operators.python import get_current_context
from airflow.operators.trigger_dagrun import TriggerDagRunOperator

from storage.db import get_connection, transaction


SPARK_JOB_DIRECTORY = "/opt/news-batch/jobs"
VERIFY_POSTGRES_HOST = "wekey-sprint-service-pg"
VERIFY_POSTGRES_DB = "wekey_verify"


def run_spark_job(filename, arguments=None):

    env = os.environ.copy()

    env["POSTGRES_HOST"] = VERIFY_POSTGRES_HOST
    env["JOBS_SOURCE"] = "fixture"

    command = [
        "spark-submit",
        "--master",
        env["NEWS_BATCH_SPARK_MASTER"],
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
        f"{SPARK_JOB_DIRECTORY}/{filename}",
    ]

    if arguments:
        command.extend(arguments)

    hook = SubprocessHook()

    try:

        result = hook.run_command(
            command=command,
            env=env,
        )

    except BaseException:

        hook.send_sigterm()
        raise

    if result.exit_code != 0:

        raise CalledProcessError(
            result.exit_code,
            command,
        )


@dag(
    dag_id="jobs_pipeline_daily",

    schedule=None,

    start_date=pendulum.datetime(
        2026,
        12,
        10,
        tz="Asia/Seoul",
    ),

    catchup=False,

    max_active_runs=1,

    is_paused_upon_creation=True,

    dagrun_timeout=timedelta(hours=3),

    default_args={
        "owner": "data",
        "retries": 2,
        "retry_delay": timedelta(minutes=5),
    },

    tags=[
        "jobs",
        "spark",
        "hdfs",
        "postgresql",
        "fixture",
    ],
)
def jobs_pipeline():

    @task
    def check_input():

        context = get_current_context()

        conf = context["dag_run"].conf or {}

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

        if source != "fixture":

            raise AirflowFailException(
                "Only fixture source is allowed"
            )

        if os.environ.get("POSTGRES_DB") != VERIFY_POSTGRES_DB:

            raise AirflowFailException(
                "Only verification database is allowed"
            )

        print(f"RUN_DATE: {run_date}")
        print(f"SOURCE: {source}")

        return {
            "run_date": run_date,
            "source": source,
        }

    @task
    def process_jobs(batch):

        run_spark_job(
            "jobs_daily.py",
            [
                "--run-date",
                batch["run_date"],
                "--source",
                batch["source"],
            ],
        )

        print("PROCESS_JOBS_SUCCESS")

    @task
    def load_jobs(batch):

        run_spark_job(
            "jobs_daily_db.py",
            [
                "--run-date",
                batch["run_date"],
                "--source",
                batch["source"],
            ],
        )

        print("LOAD_JOBS_SUCCESS")

    @task
    def calculate_match_scores():

        run_spark_job(
            "jobs_match_daily.py",
        )

        print("CALCULATE_MATCH_SCORES_SUCCESS")

    @task
    def verify_results():

        original_host = os.environ.get("POSTGRES_HOST")

        os.environ["POSTGRES_HOST"] = VERIFY_POSTGRES_HOST

        try:

            conn = get_connection()

            with transaction(conn) as cur:

                cur.execute("SELECT current_database()")

                if cur.fetchone()[0] != VERIFY_POSTGRES_DB:

                    raise AirflowFailException(
                        "Unexpected PostgreSQL database"
                    )

                # 1. 공고 및 스킬 관계 검증
                cur.execute("""
                    SELECT
                        COUNT(DISTINCT jp.id),
                        COUNT(jps.id)
                    FROM job_posting jp
                    LEFT JOIN job_posting_skill jps
                        ON jp.id = jps.job_posting_id
                    WHERE jp.source = 'work24'
                      AND jp.source_id LIKE 'FIXTURE%'
                """)

                posting_count, relation_count = cur.fetchone()

                # 2. 테스트 사용자 수 검증
                cur.execute("""
                    SELECT COUNT(*)
                    FROM app_user u
                    JOIN class c ON c.id = u.class_id
                    WHERE c.name = 'MATCH_TEST_CLASS'
                      AND u.email LIKE 'match%@example.invalid'
                """)

                user_count = cur.fetchone()[0]

                # 3. 매칭 점수 검증
                cur.execute("""
                    SELECT
                        COUNT(*),
                        MIN(jms.score),
                        MAX(jms.score)
                    FROM job_match_score jms
                    JOIN app_user u
                        ON u.id = jms.user_id
                    JOIN class c
                        ON c.id = u.class_id
                    JOIN job_posting jp
                        ON jp.id = jms.job_posting_id
                    WHERE c.name = 'MATCH_TEST_CLASS'
                      AND u.email LIKE 'match%@example.invalid'
                      AND jp.source = 'work24'
                      AND jp.source_id LIKE 'FIXTURE%'
                """)

                score_count, min_score, max_score = cur.fetchone()

                # 4. Fixture 예상 결과 비교
                actual = (
                    posting_count,
                    relation_count,
                    user_count,
                    score_count,
                    min_score,
                    max_score,
                )

                expected = (
                    5,
                    13,
                    5,
                    25,
                    0,
                    100,
                )

                if actual != expected:

                    raise AirflowFailException(
                        f"Unexpected result: "
                        f"actual={actual}, "
                        f"expected={expected}"
                    )

                print(f"POSTING_COUNT: {posting_count}")
                print(f"SKILL_RELATION_COUNT: {relation_count}")
                print(f"USER_COUNT: {user_count}")
                print(f"SCORE_COUNT: {score_count}")
                print(f"MIN_SCORE: {min_score}")
                print(f"MAX_SCORE: {max_score}")

        finally:

            if original_host is None:

                os.environ.pop("POSTGRES_HOST", None)

            else:

                os.environ["POSTGRES_HOST"] = original_host

        print("JOBS_PIPELINE_SUCCESS")

    # Task 생성
    batch = check_input()

    collect = TriggerDagRunOperator(
        task_id="collect_jobs",
        trigger_dag_id="jobs_collect_daily",
        conf={
            "run_date": (
                "{{ ti.xcom_pull(task_ids='check_input')['run_date'] }}"
            ),
        },
        wait_for_completion=True,
        poke_interval=10,
        allowed_states=["success"],
        failed_states=["failed"],
        execution_timeout=timedelta(minutes=30),
        retries=0,
    )

    processed = process_jobs(batch)

    loaded = load_jobs(batch)

    matched = calculate_match_scores()

    verified = verify_results()

    # 실행 순서 정의
    batch >> collect >> processed >> loaded >> matched >> verified


jobs_pipeline()