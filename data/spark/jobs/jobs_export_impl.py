"""Wanted 채용공고 Export 구현."""

import argparse
import json
import os
import sys
from datetime import date, datetime, time
from zoneinfo import ZoneInfo

from data.common.job_skill_requirements import skill_memberships

KST = ZoneInfo("Asia/Seoul")


INSERT_JOB = """
INSERT INTO job_posting (
    source,
    source_id,
    url,
    company_name_raw,
    title,
    description,
    keywords,
    source_job_codes,
    job_roles,
    location,
    career_type,
    career_min,
    career_max,
    employment_type,
    education,
    salary_text,
    posted_at,
    deadline_at,
    is_always_open,
    created_at,
    updated_at
)
VALUES (
    %(source)s,
    %(source_id)s,
    %(url)s,
    %(company_name_raw)s,
    %(title)s,
    %(description)s,
    %(keywords)s,
    %(source_job_codes)s,
    %(job_roles)s::text[],
    %(location)s,
    %(career_type)s,
    %(career_min)s,
    %(career_max)s,
    %(employment_type)s,
    %(education)s,
    %(salary_text)s,
    %(posted_at)s,
    %(deadline_at)s,
    %(is_always_open)s,
    NOW(),
    NOW()
)
ON CONFLICT (source, source_id) DO NOTHING
RETURNING id
"""


INSERT_SKILL = """
INSERT INTO job_posting_skill (
    job_posting_id,
    skill_id,
    is_required,
    alternative_group
)
VALUES (%s, %s, %s, %s)
ON CONFLICT (job_posting_id, skill_id) DO NOTHING
"""


def parse_args():
    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--mode",
        choices=["export", "load"],
        required=True,
    )

    parser.add_argument("--input")

    return parser.parse_args()


def parse_array(value):
    if not value:
        return []

    if isinstance(value, list):
        return value

    try:
        parsed = json.loads(value)

        if isinstance(parsed, list):
            return [str(item) for item in parsed]

    except (ValueError, TypeError):
        pass

    return [item.strip() for item in value.split(",") if item.strip()]


def parse_datetime(value, end=False):
    if not value:
        return None

    if len(value) == 10:
        day = date.fromisoformat(value)

        return datetime.combine(
            day,
            time.max if end else time.min,
            tzinfo=KST,
        )

    if value.endswith("Z"):
        value = value[:-1] + "+00:00"
    result = datetime.fromisoformat(value)

    if result.tzinfo is None:
        result = result.replace(tzinfo=KST)

    return result


# 1. HDFS Parquet 읽기
def export_jobs(input_path):
    from pyspark.sql import SparkSession

    spark = SparkSession.builder.appName("wekey-wanted-jobs-export").getOrCreate()

    spark.sparkContext.setLogLevel("WARN")

    try:
        jobs = spark.read.parquet(input_path)

        count = 0

        for row in jobs.toLocalIterator():
            record = row.asDict(recursive=True)

            if record["source"] != "wanted":
                raise ValueError("Unexpected source")

            if record.get("dataset_purpose") != "demo":
                raise ValueError("Unexpected dataset purpose")

            if record.get("service_import_approved") is not False:
                raise ValueError("Service import approval must remain false")

            print(
                "JOB_RECORD="
                + json.dumps(
                    record,
                    ensure_ascii=False,
                )
            )

            count += 1

        print(f"EXPORT_COMPLETE={count}")

    finally:
        spark.stop()


# 2. DB 입력값 구성
def build_params(record):
    payload = record["payload"]

    return {
        "source": record["source"],
        "source_id": record["source_id"],
        "job_roles": [record["predicted_role"]] if record.get("predicted_role") else [],
        "url": payload["url"],
        "company_name_raw": payload["company_name_raw"],
        "title": payload["title"],
        "description": payload["raw_text"],
        "keywords": parse_array(payload["keywords"]),
        "source_job_codes": parse_array(payload["source_job_codes"]),
        "location": payload["location"],
        "career_type": record["career_type"],
        "career_min": record["career_min"],
        "career_max": record["career_max"],
        "employment_type": payload["employment_type"],
        "education": payload["education"],
        "salary_text": payload["salary_text"],
        "posted_at": parse_datetime(record["posted_at"]),
        "deadline_at": parse_datetime(
            record["deadline_at"],
            end=True,
        ),
        "is_always_open": record["is_always_open"],
    }


# 3. PostgreSQL 적재
def connect_demo_db():
    """격리된 시연 DB에만 연결한다. DB 이름과 사용자는 고정한다."""
    import psycopg

    return psycopg.connect(
        host=os.getenv("JOBS_DEMO_DB_HOST", "127.0.0.1"),
        port=int(os.getenv("JOBS_DEMO_DB_PORT", "5432")),
        dbname="wekey_jobs_demo",
        user="wekey_jobs",
        password=os.environ.get("JOBS_DEMO_DB_PASSWORD")
        or os.environ["POSTGRES_PASSWORD"],
        connect_timeout=10,
    )


def load_jobs():
    records = []
    expected = None

    for line in sys.stdin:
        if line.startswith("JOB_RECORD="):
            records.append(json.loads(line.split("=", 1)[1]))

        elif line.startswith("EXPORT_COMPLETE="):
            expected = int(line.split("=", 1)[1])

    if not records or expected != len(records):
        raise RuntimeError("Incomplete Spark export")

    keys = {(row["source"], row["source_id"]) for row in records}

    if len(keys) != len(records):
        raise RuntimeError("Duplicate input jobs")

    inserted = 0
    relations = 0
    skipped = 0
    existing = 0
    updated_roles = 0
    expected_jobs = {}

    with connect_demo_db() as conn, conn.cursor() as cur:
        cur.execute("SELECT current_database(), current_user")

        if cur.fetchone() != (
            "wekey_jobs_demo",
            "wekey_jobs",
        ):
            raise RuntimeError("Unexpected database")

        cur.execute("SELECT slug, id FROM skill")

        skills = dict(cur.fetchall())

        if not skills:
            raise RuntimeError("Empty skill dictionary")

        print("INPUT_COUNT:", len(records))
        print("SKILL_COUNT:", len(skills))

        for record in records:
            if record["source"] != "wanted" or record["dataset_purpose"] != "demo":
                raise RuntimeError("Unexpected dataset")

            if record.get("service_import_approved") is not False:
                raise RuntimeError("Service import approval must remain false")

            if not record.get("posting_import_allowed", not record.get("review_required")):
                skipped += 1
                continue

            params = build_params(record)

            memberships = skill_memberships(record)
            expected_jobs[params["source_id"]] = memberships
            cur.execute(INSERT_JOB, params)

            result = cur.fetchone()

            if result is None:
                if params["job_roles"]:
                    cur.execute(
                        "UPDATE job_posting SET job_roles=%s::text[], updated_at=NOW() "
                        "WHERE source='wanted' AND source_id=%s "
                        "AND cardinality(job_roles)=0",
                        (params["job_roles"], params["source_id"]),
                    )
                    updated_roles += cur.rowcount
                existing += 1
                continue

            job_id = result[0]
            inserted += 1

            for slug, (required, group) in sorted(memberships.items()):
                if slug not in skills:
                    raise ValueError(f"Unknown skill: {slug}")

                cur.execute(
                    INSERT_SKILL,
                    (
                        job_id,
                        skills[slug],
                        required,
                        group,
                    ),
                )

                relations += cur.rowcount

        cur.execute("SELECT source_id FROM job_posting WHERE source = 'wanted'")
        actual_ids = [row[0] for row in cur.fetchall()]
        if len(actual_ids) != len(expected_jobs) or set(actual_ids) != set(
            expected_jobs
        ):
            raise RuntimeError("Demo job identity mismatch")
        cur.execute("""
            SELECT j.source_id, s.slug, js.is_required, js.alternative_group
            FROM job_posting_skill js
            JOIN job_posting j ON j.id = js.job_posting_id
            JOIN skill s ON s.id = js.skill_id
            WHERE j.source = 'wanted'
        """)
        actual_pairs = cur.fetchall()
        expected_pairs = {
            (key, slug, required, group)
            for key, memberships in expected_jobs.items()
            for slug, (required, group) in memberships.items()
        }
        if (
            len(actual_pairs) != len(expected_pairs)
            or set(actual_pairs) != expected_pairs
        ):
            raise RuntimeError("Demo skill relation mismatch")

        if inserted + skipped + existing != len(records):
            raise RuntimeError("Job count mismatch")

    print("INSERTED_JOBS:", inserted)
    print("INSERTED_SKILL_RELATIONS:", relations)
    print("SKIPPED_JOBS:", skipped)
    print("EXISTING_JOBS:", existing)
    print("UPDATED_JOB_ROLES:", updated_roles)
    print("EXPECTED_SKILL_RELATIONS:", len(expected_pairs))
    print("DATABASE_COMMIT_COMPLETE")


def main():
    args = parse_args()

    if args.mode == "export":
        if not args.input:
            raise ValueError("Missing input path")

        export_jobs(args.input)

    else:
        load_jobs()


if __name__ == "__main__":
    main()
