"""Service matching writer. Spark fixture matching stays on its isolated DB."""
import os
import subprocess
from datetime import timedelta
from pathlib import Path

import pendulum
from airflow.decorators import dag, task


@dag(
    dag_id="wekey_refresh_job_matches",
    start_date=pendulum.datetime(2026, 12, 20, tz="Asia/Seoul"),
    schedule="0 3 * * *",
    catchup=False,
    max_active_runs=1,
    is_paused_upon_creation=True,
)
def refresh_matches():
    @task(execution_timeout=timedelta(hours=2))
    def refresh():
        backend = Path(os.environ["WEKEY_BACKEND_DIR"]).resolve(strict=True)
        python = os.environ["WEKEY_BACKEND_PYTHON"]
        if not Path(python).is_absolute():
            raise ValueError("Absolute Python path required")
        env = os.environ.copy()
        for key in ("HOST", "PORT", "DB", "USER", "PASSWORD"):
            value = env["WEKEY_SERVICE_POSTGRES_" + key]
            if not value.strip():
                raise ValueError("Missing service database setting " + key)
            env["POSTGRES_" + key] = value
        if env["POSTGRES_HOST"] == "wekey-sprint-service-pg" or env["POSTGRES_DB"] == "wekey_verify":
            raise ValueError("Service matching cannot target the Spark fixture database")
        env["DJANGO_SETTINGS_MODULE"] = env["WEKEY_DJANGO_SETTINGS_MODULE"]
        env.pop("PYTHONHOME", None)
        env["PYTHONPATH"] = os.pathsep.join([str(backend), str(backend.parent)])
        cmd = [python, "manage.py", "refresh_all_job_matches"]
        if env.get("WEKEY_MATCH_SAVE") == "1":
            cmd.append("--save")
        subprocess.run(cmd, cwd=backend, env=env, check=True)

    refresh()


pipeline = refresh_matches()
