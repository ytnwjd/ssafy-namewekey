"""Local Spark integration fixture. No network, HDFS, service DB or Git changes."""
import gzip
import json
import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "airflow/dags"))
from gharchive_job import HOUR, aggregate, parse_hour, raw_path

end = parse_hour("2026-12-20T00:00:00Z")
with tempfile.TemporaryDirectory() as folder:
    root = Path(folder)
    os.environ.update(GH_FS=root.as_uri(), GH_OUTPUT=folder)
    for i in range(1, 49):
        hour = end - i * HOUR
        path = root / raw_path(hour).lstrip("/")
        path.parent.mkdir(exist_ok=True, parents=True)
        event = dict(id=str(i), type="PushEvent", repo=dict(id=1, name="org/one"),
                     created_at=hour.strftime("%Y-%m-%dT%H:%M:%SZ"), payload={})
        if i == 1:
            event.update(type="PullRequestEvent", payload={"pull_request": {
                "base": {"repo": {"id": 1, "language": "Python"}}}})
        with gzip.open(path, "wt") as stream:
            print(json.dumps(event), file=stream)
            if i in (1, 24, 25):
                event.update(id="s"+str(i), type="WatchEvent", payload={"action": "started"})
                for _ in range(2):
                    print(json.dumps(event), file=stream)
            if i == 1:
                event.update(id="x", repo=dict(id=2, name="org/two"), payload={"action": "other"})
                print(json.dumps(event), file=stream)
    aggregate(end, lambda candidates: ({1: "Python"}, {"fixture": True}))
    report = json.loads((root / "latest.json").read_text())
    assert report["unknown"] == 1 and report["total"] == 27, report
    assert report["languages"] == [dict(language="Python", events=26, previous=25, change=4.0)], report
    assert report["repos"] == [dict(name="org/one", stars=2, language="Python")], report
    print("GH_SPARK_FIXTURE=PASS")
