import importlib.util
import subprocess
import sys
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch


@unittest.skipUnless(importlib.util.find_spec("airflow.decorators") if
                     importlib.util.find_spec("airflow") else False, "requires Apache Airflow")
class RelatedNewsDagTest(unittest.TestCase):
    def test_import_schedule_and_refresh_command(self):
        from airflow.models import DagBag

        path = Path(__file__).resolve().parents[1] / "airflow" / "dags" / "related_news_dag.py"
        bag = DagBag(dag_folder=str(path), include_examples=False)
        self.assertEqual(bag.import_errors, {})
        dag = bag.dags["related_news"]
        task = dag.get_task("refresh")
        self.assertEqual(dag.schedule_interval, "0 2 * * *")
        self.assertEqual(dag.timezone.name, "Asia/Seoul")
        self.assertFalse(dag.catchup)
        self.assertEqual(task.upstream_task_ids, set())
        self.assertEqual(task.retries, 2)
        self.assertEqual(task.retry_delay, timedelta(minutes=5))

        interval_end = datetime(2026, 12, 5, 2, tzinfo=timezone(timedelta(hours=9)))
        with patch.dict(task.python_callable.__globals__, {
            "get_current_context": lambda: {"data_interval_end": interval_end},
        }), patch.object(subprocess, "run") as run:
            task.python_callable()
        run.assert_called_once_with([
            sys.executable, "-m", "recommendation.refresh_related_news",
            "--as-of", "2026-12-04T17:00:00Z",
        ], check=True)
