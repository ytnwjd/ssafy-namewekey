"""Run this unittest suite in the fixture scheduler against its private PostgreSQL."""

import os
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import redirect_stderr
from datetime import date, timedelta
from io import StringIO
from pathlib import Path
from queue import Queue
from tempfile import TemporaryDirectory
from time import monotonic, sleep
from types import SimpleNamespace
from unittest.mock import Mock, patch

import pendulum
import psycopg
import yaml
from airflow.models import DagBag, DagModel
from airflow.exceptions import AirflowFailException
from airflow.jobs.job import Job
from airflow.jobs.scheduler_job_runner import SchedulerJobRunner
from airflow.timetables.base import DataInterval
from airflow.utils.session import create_session
from airflow.utils.state import DagRunState
from airflow.utils.types import DagRunType
from pyspark.sql import SparkSession

from news_daily import (
    aggregate, company_keyword_terms, load_categories, load_skills, parse_period, read_articles, read_company_terms,
)
from news_daily_db import connect, input_counts, lock_date, save, utc_iso, window

DAY = "2026-11-26"
EMPTY_DAY = "2026-11-24"


def stored(day):
    with connect() as conn:
        return conn.execute(
            """SELECT company_id, article_count, category_counts, top_keywords, top_skills
               FROM news_stat_daily WHERE stat_date = %s ORDER BY company_id NULLS FIRST""",
            (day,),
        ).fetchall()


class BatchTests(unittest.TestCase):
    def test_dag_contract(self):
        dag_bag = DagBag(include_examples=False)
        self.assertEqual(dag_bag.import_errors, {})
        dag = dag_bag.get_dag("news_stat_daily")
        self.assertEqual(dag.timezone.name, "Asia/Seoul")
        self.assertEqual(dag.schedule_interval, "0 1 * * *")
        self.assertFalse(dag.catchup)
        self.assertEqual(dag.max_active_runs, 1)
        self.assertEqual(dag.dagrun_timeout.total_seconds(), 3600)
        self.assertEqual(
            {task.task_id: task.downstream_task_ids for task in dag.tasks},
            {"check_input": {"aggregate_and_save", "report"}, "aggregate_and_save": {"report"}, "report": set()},
        )
        for task in dag.tasks:
            self.assertEqual(task.retries, 2)
            self.assertEqual(task.retry_delay.total_seconds(), 300)
            self.assertFalse(task.retry_exponential_backoff)
        self.assertEqual(
            [value.isoformat() for value in window(DAY)],
            ["2026-11-25T15:00:00+00:00", "2026-11-26T15:00:00+00:00"],
        )
        check_input = dag.get_task("check_input").python_callable
        fixtures = [
            {"dag_run": SimpleNamespace(run_type="manual", conf={"stat_date": DAY})},
            {"dag_run": SimpleNamespace(run_type="scheduled"),
             "data_interval_end": pendulum.datetime(2026, 11, 27, 1, tz="Asia/Seoul")},
        ]
        for context in fixtures:
            with patch.dict(
                check_input.__globals__,
                get_current_context=lambda: context,
                input_counts=lambda stat_date: (5, 3, 2),
            ):
                self.assertEqual(check_input(), {
                    "stat_date": DAY, "start": "2026-11-25T15:00:00Z", "end": "2026-11-26T15:00:00Z",
                })
        for conf in ({}, {"stat_date": "2026-02-30"}):
            context = {"dag_run": SimpleNamespace(run_type="manual", conf=conf)}
            with patch.dict(check_input.__globals__, get_current_context=lambda: context,
                            input_counts=Mock(side_effect=AssertionError("unreachable DB"))):
                with self.assertRaises(AirflowFailException):
                    check_input()

    def test_scheduler_run_limit_and_timeout(self):
        self.assertEqual(os.environ["POSTGRES_HOST"], "postgres-fixture")
        dag = DagBag(include_examples=False).get_dag("news_stat_daily")
        dag.dagrun_timeout = timedelta(seconds=1)
        runner = SchedulerJobRunner(job=Job())
        now = pendulum.now("UTC")
        dag.dag_id = f"fixture-policy-{now.int_timestamp}"

        with create_session() as session:
            try:
                session.add(DagModel(dag_id=dag.dag_id, fileloc=dag.fileloc, is_paused=True))
                session.flush()
                runs = []
                for offset, run_type in enumerate((DagRunType.SCHEDULED, DagRunType.MANUAL), 1):
                    start = now.subtract(minutes=offset)
                    run = dag.create_dagrun(
                        run_id=f"fixture-policy-{run_type}-{now.int_timestamp}",
                        execution_date=start, data_interval=DataInterval.exact(start),
                        run_type=run_type, state=DagRunState.QUEUED, session=session,
                    )
                    runs.append(run)
                with patch.object(runner.dagbag, "get_dag", return_value=dag), \
                        patch.object(runner, "_get_next_dagruns_to_examine") as queued, \
                        patch.object(runner, "_should_update_dag_next_dagruns", return_value=False):
                    queued.return_value.all.return_value = runs
                    runner._start_queued_dagruns(session)
                    self.assertEqual([run.state for run in runs], [DagRunState.RUNNING, DagRunState.QUEUED])
                    for run in runs:
                        self.assertEqual(run.state, DagRunState.RUNNING)
                        run.start_date = now.subtract(seconds=2)
                        callback = runner._schedule_dag_run(run, session)
                        self.assertEqual(run.state, DagRunState.FAILED)
                        self.assertEqual(callback.msg, "timed_out")
                        queued.return_value.all.return_value = [candidate for candidate in runs
                                                                 if candidate.state == DagRunState.QUEUED]
                        runner._start_queued_dagruns(session)
            finally:
                session.rollback()
        print("Scheduler policy: queued second run; scheduled and manual runs timed out")

    def test_connection_failure(self):
        with patch.dict(os.environ, POSTGRES_HOST="127.0.0.1", POSTGRES_PORT="1"):
            with self.assertRaises(psycopg.OperationalError):
                input_counts(DAY)

    def test_cli_and_skill_file_errors(self):
        start, end = map(utc_iso, window(DAY))
        self.assertEqual(parse_period(["--run-date", DAY, "--start", start, "--end", end]), (DAY, window(DAY)))
        for day, left, right in [
            ("2026-02-30", start, end), (DAY, end, start), (DAY, start[:-1], end),
            (DAY, start[:-1] + "+00:00", end), (DAY, start, "2026-11-26T16:00:00Z"),
        ]:
            with self.subTest(day=day, start=left, end=right), redirect_stderr(StringIO()):
                with self.assertRaises(SystemExit) as exc:
                    parse_period(["--run-date", day, "--start", left, "--end", right])
                self.assertEqual(exc.exception.code, 2)
        valid = ["--run-date", DAY, "--start", start, "--end", end]
        for index in (0, 2, 4):
            with redirect_stderr(StringIO()), self.assertRaises(SystemExit) as exc:
                parse_period(valid[:index] + valid[index + 2:])
            self.assertEqual(exc.exception.code, 2)
        with TemporaryDirectory() as directory:
            path = Path(directory) / "skills.yaml"
            with self.assertRaises(FileNotFoundError):
                load_skills(path)
            path.write_text("skills: [", encoding="utf-8")
            with self.assertRaises(yaml.YAMLError):
                load_skills(path)
            path.write_text("", encoding="utf-8")
            with self.assertLogs("news_daily", level="WARNING"):
                self.assertEqual(load_skills(path), {})
            path.write_text("skills: [not-a-mapping]", encoding="utf-8")
            with self.assertRaises(ValueError):
                load_skills(path)
            path = Path(directory) / "categories.yaml"
            with self.assertRaises(FileNotFoundError):
                load_categories(path)
            path.write_text("", encoding="utf-8")
            with self.assertRaises(ValueError):
                load_categories(path)
            path.write_text("categories: [", encoding="utf-8")
            with self.assertRaises(yaml.YAMLError):
                load_categories(path)
            source = Path(os.environ["NEWS_BATCH_CATEGORIES_PATH"]).read_text(encoding="utf-8")
            path.write_text(source.replace("name: 채용", "name: 계약에 없는 분류"), encoding="utf-8")
            with self.assertRaises(ValueError):
                load_categories(path)

    def test_spark_and_postgres(self):
        self.assertEqual(os.environ["POSTGRES_HOST"], "postgres-fixture")
        self.assertEqual(os.environ["POSTGRES_DB"], "batch_fixture")
        spark = (
            SparkSession.builder.master("local[2]").appName("F805 fixture")
            .config("spark.jars", "/opt/airflow/jdbc/postgresql.jar")
            .config("spark.sql.shuffle.partitions", 2)
            .getOrCreate()
        )
        self.addCleanup(spark.stop)
        skills = load_skills(os.environ["NEWS_BATCH_SKILLS_PATH"])
        categories = load_categories(os.environ["NEWS_BATCH_CATEGORIES_PATH"])
        company_terms = read_company_terms(spark)

        def calculate(day, dictionary=skills):
            return aggregate(read_articles(spark, window(day)), dictionary, categories, company_terms)

        def replace(day, rows):
            with connect() as conn:
                lock_date(conn, day)
                save(conn, day, rows, input_counts(day), categories)

        self.assertEqual(input_counts(DAY), (5, 3, 2))
        results = calculate(DAY)
        totals = results[None]
        self.assertEqual(totals["article_count"], 5)
        self.assertEqual(totals["category_counts"], {
            "규제·소송": 0, "투자·M&A": 0, "실적": 1, "채용": 1,
            "인사·조직": 0, "신사업·기술": 1, "기타": 2,
        })
        self.assertEqual(totals["top_keywords"], [
            {"keyword": "Beta", "count": 2}, {"keyword": "gamma", "count": 2},
            {"keyword": "alpha", "count": 1},
        ])
        self.assertEqual(totals["top_skills"], [
            {"slug": "python", "count": 2},
            *({"slug": slug, "count": 1} for slug in ("cpp", "csharp", "dotnet", "java", "javascript", "spark")),
        ])
        self.assertEqual(set(results), {None, 11, 22})
        self.assertEqual([results[key]["article_count"] for key in (11, 22)], [2, 1])
        for row in results.values():
            self.assertEqual(set(row["category_counts"]), set(categories))
            self.assertEqual(sum(row["category_counts"].values()), row["article_count"])
        self.assertEqual(calculate(DAY, {})[None]["top_skills"], [])
        keywords = ",".join(f"'word-{number:02d}'" for number in range(12))
        many_terms = spark.sql(f"""
            SELECT 1 AS id, TIMESTAMP '2026-11-26 00:00:00' AS collected_at,
                   'Example' AS title, CAST(NULL AS STRING) AS summary,
                   'Example' AS category, array({keywords}) AS keywords,
                   CAST(array() AS ARRAY<INT>) AS company_ids
        """)
        many_skills = {f"skill-{number:02d}": "Example" for number in range(12)}
        ranked = aggregate(many_terms, many_skills, categories, company_terms)[None]
        self.assertEqual(
            ranked["top_keywords"],
            [{"keyword": f"word-{number:02d}", "count": 1} for number in range(10)],
        )
        self.assertEqual(ranked["top_skills"],
                         [{"slug": f"skill-{number:02d}", "count": 1} for number in range(10)])
        unicode_articles = spark.sql("""
            SELECT id, TIMESTAMP(collected_at) AS collected_at, '' AS title,
                   CAST(NULL AS STRING) AS summary, '채용' AS category, keywords, company_ids
            FROM VALUES
              (9, '2026-11-26 02:00:00', array('later'), array(11)),
              (5, '2026-11-26 01:00:00', array('  Straße ', 'STRASSE', 'Café', '', NULL, '  '), array(11)),
              (3, '2026-11-26 02:00:00', array('strasse', 'Café', 'LATER'), array(22)),
              (1, '2026-11-26 03:00:00', array('STRASSE', 'LÁBS', 'café', 'WEISS'), array(22))
            AS articles(id, collected_at, keywords, company_ids)
        """)
        excluded = company_keyword_terms(spark.sql("SELECT '  Lábs ' AS name, array('Weiß') AS aliases"))
        one = aggregate(unicode_articles.repartition(1), {}, categories, excluded)
        many = aggregate(unicode_articles.repartition(5), {}, categories, excluded)
        self.assertEqual(one, many)
        self.assertEqual(one[None]["top_keywords"], [
            {"keyword": "Café", "count": 3}, {"keyword": "Straße", "count": 3},
            {"keyword": "LATER", "count": 2},
        ])
        self.assertEqual(one[11]["top_keywords"], [
            {"keyword": "Café", "count": 1}, {"keyword": "Straße", "count": 1},
            {"keyword": "later", "count": 1},
        ])
        self.assertEqual(one[22]["top_keywords"], [
            {"keyword": "Café", "count": 2}, {"keyword": "strasse", "count": 2},
            {"keyword": "LATER", "count": 1},
        ])
        self.assertEqual(input_counts(EMPTY_DAY), (0, 0, 0))
        empty = calculate(EMPTY_DAY)
        self.assertEqual(len(empty), 1)

        replace(EMPTY_DAY, empty)
        replace(DAY, results)
        original = stored(DAY)
        self.assertEqual(len(original), 3)
        self.assertEqual(stored(EMPTY_DAY), [(None, 0, dict.fromkeys(categories, 0), [], [])])
        replace(DAY, calculate(DAY))
        self.assertEqual(stored(DAY), original)

        def execute(sql, params=None):
            with connect() as conn:
                cursor = conn.execute(sql, params)
                return cursor.fetchall() if cursor.description else None

        def can_lock(day):
            return execute(
                "SELECT pg_try_advisory_xact_lock(801804, %s)", (date.fromisoformat(day).toordinal(),),
            )[0][0]

        with self.assertRaises(psycopg.errors.UniqueViolation):
            execute("""INSERT INTO news_stat_daily
                           (stat_date, company_id, article_count, category_counts,
                            top_keywords, top_skills, computed_at)
                       SELECT stat_date, company_id, article_count, category_counts,
                              top_keywords, top_skills, computed_at
                       FROM news_stat_daily WHERE stat_date = %s AND company_id IS NULL""", (DAY,))

        # Fail after deleting the date and during its inserts.
        other_date = stored(EMPTY_DAY)
        select_physical = "SELECT * FROM news_stat_daily ORDER BY stat_date, company_id NULLS FIRST"
        before_failure = execute(select_physical)
        execute("""ALTER TABLE news_stat_daily ADD CONSTRAINT fixture_reject_company
                   CHECK (company_id IS DISTINCT FROM 22) NOT VALID""")
        try:
            with self.assertRaises(psycopg.errors.CheckViolation):
                replace(DAY, results)
            self.assertEqual(execute(select_physical), before_failure)
            self.assertTrue(can_lock(DAY))
        finally:
            execute("ALTER TABLE news_stat_daily DROP CONSTRAINT fixture_reject_company")
        execute("""ALTER TABLE news_stat_daily ADD CONSTRAINT fixture_reject_first
                   CHECK (company_id IS NOT NULL) NOT VALID""")
        try:
            with self.assertRaises(psycopg.errors.CheckViolation):
                replace(DAY, results)
            self.assertEqual(execute(select_physical), before_failure)
        finally:
            execute("ALTER TABLE news_stat_daily DROP CONSTRAINT fixture_reject_first")

        execute("DELETE FROM article_company WHERE article_id = 2 AND company_id = 22")
        try:
            replace(DAY, calculate(DAY))
            self.assertEqual([row[0] for row in stored(DAY)], [None, 11])
        finally:
            execute("INSERT INTO article_company VALUES (2, 22)")

        execute("UPDATE news_article SET collected_at = collected_at + interval '10 days' WHERE id IN (2,3,4,6,7)")
        try:
            replace(DAY, calculate(DAY))
            self.assertEqual(stored(DAY), other_date)
        finally:
            execute("UPDATE news_article SET collected_at = collected_at - interval '10 days' WHERE id IN (2,3,4,6,7)")

        # An outside reader keeps the former complete day until the owner commits.
        contender_pid = Queue()
        counts = (5, 3, 2)

        def contender():
            with connect() as conn:
                conn.execute("SET LOCAL statement_timeout = '10s'")
                contender_pid.put(conn.info.backend_pid)
                lock_date(conn, DAY)
                save(conn, DAY, results, counts, categories)
                self.assertFalse(can_lock(DAY))
                self.assertTrue(can_lock(EMPTY_DAY))

        with ThreadPoolExecutor(max_workers=1) as pool:
            with connect() as conn:
                lock_date(conn, DAY)
                save(conn, DAY, results, counts, categories)
                future = pool.submit(contender)
                pid = contender_pid.get(timeout=5)
                deadline = monotonic() + 5
                while monotonic() < deadline:
                    waiting = execute(
                        "SELECT EXISTS (SELECT FROM pg_locks WHERE pid=%s AND locktype='advisory' AND NOT granted)",
                        (pid,),
                    )[0][0]
                    if waiting:
                        break
                    sleep(0.05)
                else:
                    self.fail("The second writer did not wait for the date lock")
                self.assertFalse(future.done())
                self.assertEqual(stored(DAY), other_date)
            future.result(timeout=12)

        self.assertEqual(stored(DAY), original)
        self.assertEqual(stored(EMPTY_DAY), other_date)
        self.assertTrue(can_lock(DAY))
        before_invalid = execute(select_physical)
        with self.assertRaisesRegex(RuntimeError, "Input count mismatch"):
            with connect() as conn:
                lock_date(conn, DAY)
                save(conn, DAY, results, (6, 3, 2), categories)
        self.assertEqual(stored(DAY), original)
        self.assertEqual(execute(select_physical), before_invalid)
        self.assertTrue(can_lock(DAY))
        print("F805 input=5 overall=5 pairs=3 companies=2 rows=3 empty_rows=1 "
              "rerun=identical stale=removed transition=empty rollback=preserved concurrent=serialized")


if __name__ == "__main__":
    unittest.main(verbosity=2)
