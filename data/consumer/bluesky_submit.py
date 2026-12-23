"""Submit one Bluesky job to the dedicated session cluster."""

import argparse
import json
import subprocess
import time
from pathlib import Path
from urllib.request import urlopen

REST = "http://bluesky-jobmanager:8081"
ROOT = Path("/opt/flink/checkpoints")
TERMINAL_STATES = {"FINISHED", "FAILED", "CANCELED", "SUSPENDED"}
JOB_NAME = "bluesky trends"
REQUIRED_SLOTS = 3


def get_json(path):
    with urlopen(REST + path, timeout=5) as response:
        return json.load(response)


def active_jobs(jobs):
    return [job for job in jobs if job["state"] not in TERMINAL_STATES]


def submission_command(root, restore=None):
    """Refuse a fresh start over retained checkpoints; require explicit restore."""
    root = root.resolve()
    command = ["/opt/flink/bin/flink", "run", "-d"]
    if restore is not None:
        path = Path(restore).resolve()
        if not path.is_relative_to(root) or not (path / "_metadata").is_file():
            raise RuntimeError("Restore must name a checkpoint directory under /opt/flink/checkpoints")
        command.extend(["-s", path.as_uri()])
    elif any(root.glob("*/chk-*/_metadata")):
        raise RuntimeError(
            "Retained checkpoints exist. Select a compatible checkpoint and use --restore."
        )
    command.extend(["-py", "/opt/flink/usrlib/consumer/run_bluesky_job.py"])
    return command


def submit(restore=None):
    # Check jobs before slots: an existing healthy job can occupy every slot.
    for _ in range(60):
        try:
            jobs = get_json("/jobs/overview")["jobs"]
            active = active_jobs(jobs)
            if active:
                if restore is not None or any(job["name"] != JOB_NAME for job in active):
                    raise RuntimeError("An active Flink job already exists; do not submit another.")
                if len(active) != 1:
                    raise RuntimeError("Multiple active Bluesky jobs already exist; inspect the cluster.")
                print("Bluesky job already active; skipped duplicate submission.", flush=True)
                return

            overview = get_json("/overview")
        except (OSError, ValueError):
            time.sleep(5)
            continue

        if overview["slots-available"] >= REQUIRED_SLOTS:
            # Recheck immediately before submission. Compose runs one submitter;
            # operators must not run concurrent manual submissions.
            if active_jobs(get_json("/jobs/overview")["jobs"]):
                raise RuntimeError("A job became active while waiting; inspect before retrying.")
            subprocess.run(submission_command(ROOT, restore), check=True)
            return
        time.sleep(5)

    raise RuntimeError("Flink did not expose three available slots within the startup timeout.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--restore", help="Absolute compatible checkpoint directory")
    args = parser.parse_args()
    submit(args.restore)


if __name__ == "__main__":
    main()
