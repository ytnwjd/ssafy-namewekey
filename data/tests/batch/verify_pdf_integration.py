"""Run against the dedicated integration Compose project."""

import hashlib
import os
import subprocess
from datetime import timedelta
from pathlib import Path
from time import monotonic, sleep
from uuid import uuid4

from airflow.models import DagRun, TaskInstance
from airflow.utils import timezone
from airflow.utils.session import create_session
from news_daily_db import connect

DAY = "2026-11-26"
EMPTY = "2026-11-24"


def trigger(day):
    run_id = f"pdf-integration-{uuid4().hex[:10]}"
    subprocess.run(["airflow", "dags", "trigger", "news_stat_daily", "-r", run_id,
                    "-c", '{"stat_date":"' + day + '"}'], check=True)
    return run_id


def wait_for(run_id, wanted, task=None, attempt=None):
    deadline = monotonic() + 150
    while monotonic() < deadline:
        with create_session() as session:
            model = TaskInstance if task else DagRun
            query = session.query(model).filter_by(dag_id="news_stat_daily", run_id=run_id)
            if task:
                query = query.filter_by(task_id=task)
            item = query.one_or_none()
            if item and item.state == wanted and (attempt is None or item.try_number == attempt):
                return
            if item and item.state in ("failed", "upstream_failed") and wanted != "failed":
                raise AssertionError((run_id, task, item.state))
        sleep(1)
    raise TimeoutError((run_id, task, wanted, attempt))


def make_retry_due(run_id, attempt, task_id="report"):
    # Advance only the isolated task's retry clock. The scheduler still launches the retry.
    wait_for(run_id, "up_for_retry", task_id, attempt)
    with create_session() as session:
        task = session.query(TaskInstance).filter_by(
            dag_id="news_stat_daily", run_id=run_id, task_id=task_id,
        ).one()
        print(f"RETRY_WAIT run={run_id} task={task_id} try={task.try_number} "
              f"start={task.start_date} end={task.end_date}", flush=True)
        task.end_date = timezone.utcnow() - timedelta(minutes=6)


def snapshot(day):
    with connect() as conn:
        return conn.execute(
            "SELECT * FROM news_stat_daily WHERE stat_date = %s ORDER BY company_id NULLS FIRST",
            (day,),
        ).fetchall()


def upstream(run_id):
    with create_session() as session:
        return {task.task_id: (task.try_number, task.start_date, task.end_date)
                for task in session.query(TaskInstance).filter_by(
                    dag_id="news_stat_daily", run_id=run_id,
                ) if task.task_id in {"check_input", "aggregate_and_save"}}


def digest(path):
    content = path.read_bytes()
    assert content.startswith(b"%PDF-"), path
    return hashlib.sha256(content).hexdigest()


def replay_regressions():
    def values():
        return [row[1:7] for row in snapshot(DAY)]

    expected = values()
    wait_for(trigger(DAY), "success")
    assert values() == expected
    print("I05 replay values unchanged", flush=True)

    with connect() as conn:
        conn.execute("""INSERT INTO news_article VALUES
                     (808803, '2026-11-26T06:00:00Z', 'Python arrived late', NULL, '채용', ARRAY['Beta'])""")
        conn.commit()
        try:
            wait_for(trigger(DAY), "success")
            assert snapshot(DAY)[0][3] == 6
        finally:
            conn.execute("DELETE FROM news_article WHERE id = 808803")
            conn.commit()
    wait_for(trigger(DAY), "success")
    assert values() == expected
    print("I10 late article 5 → 6 → 5", flush=True)

    before = snapshot(DAY)
    with connect() as conn:
        conn.execute("ALTER TABLE news_stat_daily ADD CONSTRAINT integration_reject CHECK (company_id <> 22) NOT VALID")
        conn.commit()
        try:
            run = trigger(DAY)
            for attempt in (1, 2):
                wait_for(run, "up_for_retry", "aggregate_and_save", attempt)
                assert snapshot(DAY) == before
                make_retry_due(run, attempt, "aggregate_and_save")
            wait_for(run, "failed")
            assert snapshot(DAY) == before
        finally:
            conn.execute("ALTER TABLE news_stat_daily DROP CONSTRAINT integration_reject")
            conn.commit()
    print(f"I04 rollback preserved run={run}", flush=True)

    with connect() as conn:
        conn.execute("ALTER ROLE batch_fixture NOLOGIN")
        conn.commit()
        try:
            run = trigger(DAY)
            for attempt in (1, 2):
                make_retry_due(run, attempt, "check_input")
            wait_for(run, "failed", "check_input", 3)
            wait_for(run, "failed")
        finally:
            conn.execute("ALTER ROLE batch_fixture LOGIN")
            conn.commit()
    assert snapshot(DAY) == before
    print(f"I03 connection failure three tries run={run}", flush=True)


def main():
    assert os.environ.get("NEWS_BATCH_INTEGRATION_VERIFY") == "1"
    assert os.environ["POSTGRES_HOST"] == "postgres-fixture"
    assert os.environ["POSTGRES_DB"] == "batch_fixture"
    directory = Path(os.environ["REPORT_DIR"])
    normal = directory / "daily_report_20261126.pdf"
    empty = directory / "daily_report_20261124.pdf"
    for day, path, expected in [(DAY, normal, [5, 2, 1]), (EMPTY, empty, [0])]:
        run = trigger(day)
        wait_for(run, "success")
        rows = snapshot(day)
        assert [row[3] for row in rows] == expected
        if day == EMPTY:
            assert len(rows[0][4]) == 7 and set(rows[0][4].values()) == {0}
            assert rows[0][5:7] == ([], [])
        print(f"SUCCESS {run} {path} SHA256={digest(path)} db={rows}", flush=True)

    original_hash = digest(normal)
    fault = normal.with_suffix(".pdf.tmp")
    for recover in (False, True):
        fault.mkdir()
        try:
            run = trigger(DAY)
            wait_for(run, "up_for_retry", "report", 1)
            stored, upstream_before = snapshot(DAY), upstream(run)
            assert digest(normal) == original_hash
            if recover:
                fault.rmdir()
                make_retry_due(run, 1)
                wait_for(run, "success", "report", 2)
                wait_for(run, "success")
                digest(normal)
            else:
                make_retry_due(run, 1)
                make_retry_due(run, 2)
                wait_for(run, "failed", "report", 3)
                wait_for(run, "failed")
                after_failure = digest(normal)
                assert after_failure == original_hash
                print(f"PDF_PRESERVED run={run} before={original_hash} after={after_failure}", flush=True)
            assert snapshot(DAY) == stored
            assert upstream(run) == upstream_before
            with create_session() as session:
                report = session.query(TaskInstance).filter_by(
                    dag_id="news_stat_daily", run_id=run, task_id="report",
                ).one()
                print(f"PDF_RETRY run={run} recover={recover} state={report.state} "
                      f"try={report.try_number} start={report.start_date} end={report.end_date} "
                      f"upstream={upstream_before} db_unchanged=true", flush=True)
        finally:
            if fault.is_dir():
                fault.rmdir()
    replay_regressions()


if __name__ == "__main__":
    main()
