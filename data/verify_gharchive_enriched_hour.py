"""Real HDFS one-hour verification; never publish a partial daily report."""
import json
import sys
from pathlib import Path

from pyspark.sql import SparkSession, functions as f

sys.path.insert(0, str(Path(__file__).resolve().parent / "airflow/dags"))
from gharchive_job import HOUR, ensure_partition, parse_hour, rollup

hour = parse_hour("2026-12-20T00:00:00Z")
end = hour + HOUR
info = json.loads(Path(sys.argv[1]).read_text(encoding="utf8"))
labels = {int(r): v for r, v in info["labels"].items()}
candidates = {int(r): v for r, v in info["candidates"].items()}
spark = SparkSession.builder.appName("wekey-gharchive-enriched-hour").getOrCreate()
spark.sparkContext.setLogLevel("WARN")
spark.conf.set("spark.sql.session.timeZone", "UTC")


def lookup(rows):
    assert dict(rows) == candidates, "Spark candidate mismatch"
    return labels, info["stats"]


try:
    # Exercise both windows with event ID duplication and a known/unknown label.
    now = int(end.timestamp())
    frame = spark.createDataFrame([
        ("a", now-1, 1, "org/one", True),
        ("a", now-1, 1, "org/one", True),
        ("b", now-86401, 1, "org/one", True),
        ("c", now-2, 1, "org/one", False),
        ("d", now-2, 2, "org/two", True),
        ("e", now, 1, "org/one", True),
    ], "id string, ts long, rid long, name string, star boolean")
    fixture = rollup(frame, end, lambda rows: ({1:"Python"}, {"fixture": True}))
    assert fixture["total"] == 3 and fixture["unknown"] == 1
    assert fixture["languages"] == [{"language":"Python","events":2,"previous":1,"change":100.0}]
    assert sum(r["stars"] for r in fixture["repos"]) == 2
    print("SPARK_FIXTURE=PASS", flush=True)
    root = "hdfs://namenode:8020"
    dst = ensure_partition(spark, root, hour)
    assert ensure_partition(spark, root, hour) == dst
    events = spark.read.parquet(dst).cache()
    assert events.count() == 4335
    assert events.select("id").distinct().count() == 4335
    assert events.where("star").count() == 176
    assert events.where(f"ts < {int(hour.timestamp())} OR ts >= {int(end.timestamp())}").count() == 0
    report = rollup(events, end, lookup)
    assert report["total"] == 4335
    assert 0 <= report["unknown"] < report["total"]
    assert sum(r["events"] for r in report["languages"]) + report["unknown"] == 4335
    expected = [(r["repo"]["name"], r["stars"], labels.get(r["rid"])) for r in
                events.where("star").groupBy("rid").agg(
                    f.max(
                        f.struct("ts", "name")
                    ).alias("repo"),
                    f.count("*").alias("stars")
                ).orderBy(f.desc("stars"), "rid").limit(20).collect()]
    assert [(r["name"], r["stars"], r["language"]) for r in report["repos"]] == expected
    print("EVENTS=4335 STARS=176 REPOSITORIES=3380", flush=True)
    print("LANGUAGE_COVERAGE=%.2f%%" % (100*(4335-report["unknown"])/4335), flush=True)
    print("GH_REPORT=" + json.dumps(report, ensure_ascii=True), flush=True)
    print("GH_HDFS_ENRICHED_HOUR=PASS", flush=True)
finally:
    spark.stop()
