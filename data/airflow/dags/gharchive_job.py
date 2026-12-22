"""GH Archive hourly ingestion and activity snapshot. All boundaries are UTC."""
import argparse
import gzip
import json
import os
import tempfile
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

UTC = timezone.utc
HOUR = timedelta(hours=1)


def parse_hour(value):
    dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if dt.tzinfo is None or dt.minute or dt.second or dt.microsecond:
        raise ValueError("Expected a timezone-aware hour")
    return dt.astimezone(UTC)


def raw_path(hour):
    return f"/raw/gharchive/dt={hour:%Y-%m-%d}/{hour:%Y-%m-%d}-{hour.hour}.json.gz"


def capture(hour):
    import requests

    if hour + HOUR > datetime.now(UTC):
        raise ValueError("Hour is still open")
    path = raw_path(hour)
    url = os.getenv("WEBHDFS_URL", "http://namenode:9870").rstrip("/") + "/webhdfs/v1"
    user = os.getenv("HDFS_USER", "hadoop")

    def hdfs(method, key, op, **params):
        response = requests.request(method, url + key, params={"op": op, "user.name": user, **params},
                                    allow_redirects=False, timeout=45)
        if op == "GETFILESTATUS" and response.status_code == 404:
            return None
        response.raise_for_status()
        if op == "CREATE":
            if response.status_code != 307:
                raise RuntimeError("Expected DataNode redirect")
            return response.headers["Location"]
        return response.json()

    existing = hdfs("GET", path, "GETFILESTATUS")
    if existing:
        if existing["FileStatus"]["length"] <= 0:
            raise ValueError("Empty archive on HDFS")
        return path
    source = "https://data.gharchive.org/" + path.split("/")[-1]
    with tempfile.TemporaryFile() as fp:
        with requests.get(source, stream=True, timeout=(10, 120)) as r:
            r.raise_for_status()
            for chunk in r.iter_content(1024 * 1024):
                fp.write(chunk)
        size = fp.tell()
        fp.seek(0)
        with gzip.GzipFile(fileobj=fp) as gz:
            if not json.loads(gz.readline()).get("id"):
                raise ValueError("Invalid archive")
            while gz.read(1024 * 1024):
                pass
        fp.seek(0)
        tmp = path + "." + uuid.uuid4().hex + ".part"
        try:
            target = hdfs("PUT", tmp, "CREATE", overwrite="false", replication=1, createparent="true")
            with requests.put(target, data=fp, timeout=300) as resp:
                resp.raise_for_status()
            if hdfs("GET", tmp, "GETFILESTATUS")["FileStatus"]["length"] != size:
                raise IOError("Short HDFS write")
            if not hdfs("PUT", tmp, "RENAME", destination=path)["boolean"]:
                raise IOError("HDFS rename failed")
        except Exception:
            hdfs("DELETE", tmp, "DELETE")
            raise
    return path


def window_rows(events, end):
    from pyspark.sql import functions as f

    now = int(end.timestamp())
    return events.where((f.col("ts") >= now - 172800) & (f.col("ts") < now)).dropDuplicates(["id"])


def repository_candidates(rows):
    from pyspark.sql import functions as f

    return [(r["rid"], r["repo"]["name"]) for r in rows.groupBy("rid").agg(
        f.max(f.struct("ts", "name")).alias("repo"), f.count("*").alias("events")
    ).orderBy(f.desc("events"), "rid").toLocalIterator()]


def rollup(events, end, metadata_lookup=None):
    from pyspark.sql import functions as f

    now = int(end.timestamp())
    rows = window_rows(events, end)
    if metadata_lookup is None:
        from gharchive_metadata import resolve

        metadata_lookup = resolve
    mapping, stats = metadata_lookup(repository_candidates(rows))
    print("GH_METADATA", json.dumps(stats, ensure_ascii=True), flush=True)
    labels = events.sparkSession.createDataFrame(
        [(int(rid), language) for rid, language in mapping.items() if language],
        "rid long, language string",
    )
    data = rows.join(labels, "rid", "left").withColumn(
        "recent", (f.col("ts") >= now - 86400).cast("long")
    ).cache()
    try:
        languages = data.groupBy("language").agg(
            f.sum("recent").alias("current"), f.sum(1 - f.col("recent")).alias("previous")
        ).orderBy(f.desc("current"), "language").collect()
        trending = data.where("recent = 1 AND star").groupBy("rid").agg(
            f.max(f.struct("ts", "name")).alias("repo"), f.count("*").alias("stars"),
            f.max("language").alias("language")
        ).orderBy(f.desc("stars"), "rid").limit(20).collect()
        return summarize(languages, trending, end)
    finally:
        data.unpersist()


def summarize(languages, trending, end):
    total = unknown = 0
    result = []
    for row in languages:
        n, prev = row["current"], row["previous"]
        total += n
        if not row["language"]:
            unknown += n
            continue
        change = round((n - prev) * 100 / prev, 1) if prev else None
        result.append(dict(language=row["language"], events=n, previous=prev, change=change))
    repos = [dict(name=r["repo"]["name"], stars=r["stars"], language=r["language"]) for r in trending]
    return dict(end=end.isoformat(), total=total, unknown=unknown, languages=result, repos=repos)


def project(spark, path):
    from pyspark.sql import functions as f

    schema = ("id string, type string, created_at string, repo struct<id:bigint,name:string>, "
              "payload struct<action:string>")
    raw = spark.read.schema(schema).option("mode", "FAILFAST").json(path)
    return raw.select(
        "id", f.unix_timestamp("created_at", "yyyy-MM-dd'T'HH:mm:ssX").alias("ts"),
        f.col("repo.id").alias("rid"), f.col("repo.name").alias("name"),
        f.coalesce((f.col("type") == "WatchEvent") & (f.col("payload.action") == "started"),
                   f.lit(False)).alias("star"),
    ).where("id IS NOT NULL AND ts IS NOT NULL AND rid IS NOT NULL AND name IS NOT NULL")


def publish(report, folder):
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / "latest.json"
    if target.exists() and json.loads(target.read_text())["end"] > report["end"]:
        return
    with tempfile.NamedTemporaryFile(mode="w", dir=folder, delete=False, encoding="utf8") as tmp:
        json.dump(report, tmp, ensure_ascii=False)
    os.chmod(tmp.name, 0o644)
    os.replace(tmp.name, target)


def ensure_partition(spark, root, hour):
    """Only reuse committed v2 data; never rename onto an incomplete destination."""
    jpath = spark._jvm.org.apache.hadoop.fs.Path
    fs = jpath(root + "/").getFileSystem(spark._jsc.hadoopConfiguration())
    dst = root + f"/processed/gharchive/v2/{hour:%Y%m%d%H}"
    if fs.exists(jpath(dst + "/_SUCCESS")):
        return dst
    if fs.exists(jpath(dst)):
        raise RuntimeError("Incomplete Parquet partition: " + dst)
    src = root + raw_path(hour)
    if not fs.exists(jpath(src)):
        raise FileNotFoundError(src)
    tmp = dst + "-" + uuid.uuid4().hex
    try:
        project(spark, src).write.parquet(tmp)
        if not fs.exists(jpath(tmp + "/_SUCCESS")):
            raise RuntimeError("Missing Parquet success marker")
        if fs.exists(jpath(dst)) or not fs.rename(jpath(tmp), jpath(dst)):
            raise RuntimeError("Parquet publish failed")
    finally:
        fs.delete(jpath(tmp), True)
    return dst


def aggregate(end, metadata_lookup=None):
    from pyspark.sql import SparkSession

    spark = SparkSession.builder.appName("wekey-gharchive").getOrCreate()
    try:
        spark.conf.set("spark.sql.session.timeZone", "UTC")
        root = os.getenv("GH_FS", "hdfs://namenode:8020").rstrip("/")
        paths = [ensure_partition(spark, root, end - HOUR * offset)
                 for offset in range(48, 0, -1)]
        report = rollup(spark.read.parquet(*paths), end, metadata_lookup)
        if not report["total"]:
            raise ValueError("No usable events")
        publish(report, Path(os.getenv("GH_OUTPUT", "/opt/gh-output")))
        print("GH_SNAPSHOT", report["end"], report["total"], report["unknown"])
    finally:
        spark.stop()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("mode", choices=["collect", "spark"])
    parser.add_argument("end")
    args = parser.parse_args()
    boundary = parse_hour(args.end)
    if args.mode == "collect":
        for i in range(48, 0, -1):
            print(capture(boundary - HOUR * i), flush=True)
    else:
        aggregate(boundary)
