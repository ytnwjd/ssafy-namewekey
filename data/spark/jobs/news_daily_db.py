"""Database and processing-window helpers shared by Airflow and Spark."""

import os
from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

import psycopg
from psycopg.types.json import Jsonb

SEOUL = ZoneInfo("Asia/Seoul")
DATE_PREDICATE = "collected_at >= %s AND collected_at < %s"


def window(stat_date):
    day = date.fromisoformat(stat_date)
    if day.isoformat() != stat_date:
        raise ValueError("Expected a KST processing date in YYYY-MM-DD")
    return tuple(
        datetime.combine(value, time.min, SEOUL).astimezone(timezone.utc)
        for value in (day, day + timedelta(days=1))
    )


def utc_iso(value):
    return value.isoformat(timespec="seconds").replace("+00:00", "Z")


def connect():
    return psycopg.connect(
        host=os.environ["POSTGRES_HOST"],
        port=os.environ["POSTGRES_PORT"],
        dbname=os.environ["POSTGRES_DB"],
        user=os.environ["POSTGRES_USER"],
        password=os.environ["POSTGRES_PASSWORD"],
        connect_timeout=5,
    )


def input_counts(stat_date):
    with connect() as conn:
        kind = conn.execute(
            """SELECT atttypid = 'timestamptz'::regtype FROM pg_attribute
               WHERE attrelid = 'news_article'::regclass AND attname = 'collected_at'
                 AND NOT attisdropped"""
        ).fetchone()
        if kind != (True,):
            raise RuntimeError("Input contract requires news_article.collected_at TIMESTAMPTZ")
        return conn.execute(
            f"""WITH articles AS (SELECT id FROM news_article WHERE {DATE_PREDICATE})
                SELECT (SELECT count(*) FROM articles),
                       count(DISTINCT (ac.article_id, ac.company_id)),
                       count(DISTINCT ac.company_id)
                FROM article_company ac JOIN articles a ON ac.article_id = a.id""",
            window(stat_date),
        ).fetchone()


def lock_date(conn, stat_date):
    # Hold the transaction lock from before the JDBC read through commit.
    conn.execute(
        "SELECT pg_advisory_xact_lock(801804, %s)",
        (date.fromisoformat(stat_date).toordinal(),),
    )
    columns = dict(
        (name, (kind, required))
        for name, kind, required in conn.execute(
            """SELECT attname, format_type(atttypid, atttypmod), attnotnull
               FROM pg_attribute
               WHERE attrelid = 'news_stat_daily'::regclass AND attnum > 0 AND NOT attisdropped"""
        )
    )
    expected = {
        "stat_date": ("date", True), "company_id": ("integer", False),
        "article_count": ("integer", True), "category_counts": ("jsonb", True),
        "top_keywords": ("jsonb", True), "top_skills": ("jsonb", True),
        "computed_at": ("timestamp with time zone", True),
    }
    if any(columns.get(name) != definition for name, definition in expected.items()):
        raise RuntimeError("news_stat_daily column types or nullability differ from the batch contract")
    foreign_key = conn.execute(
        """SELECT 1 FROM pg_constraint
           WHERE contype = 'f' AND convalidated
             AND conrelid = 'news_stat_daily'::regclass AND confrelid = 'company'::regclass
             AND conkey = ARRAY[(SELECT attnum FROM pg_attribute
                                 WHERE attrelid = conrelid AND attname = 'company_id')]
             AND confkey = ARRAY[(SELECT attnum FROM pg_attribute
                                  WHERE attrelid = confrelid AND attname = 'id')]"""
    ).fetchone()
    if foreign_key is None:
        raise RuntimeError("news_stat_daily.company_id requires a foreign key to company.id")
    inferred_indexes = conn.execute(
        """SELECT indnullsnotdistinct
           FROM pg_index
           WHERE indrelid = 'news_stat_daily'::regclass
             AND indisunique AND indisvalid AND indisready AND indimmediate
             AND indpred IS NULL AND indexprs IS NULL AND indnkeyatts = 2
             AND (SELECT array_agg(attname::text ORDER BY attname)
                  FROM pg_attribute WHERE attrelid = indrelid
                    AND attnum IN (indkey[0], indkey[1]))
                 = ARRAY['company_id', 'stat_date']"""
    ).fetchall()
    if (True,) not in inferred_indexes:
        raise RuntimeError("news_stat_daily requires UNIQUE (stat_date, company_id) NULLS NOT DISTINCT")


INSERT = """
    INSERT INTO news_stat_daily
        (stat_date, company_id, article_count, category_counts,
         top_keywords, top_skills, computed_at)
    VALUES (%s, %s, %s, %s, %s, %s, %s)
"""


def save(conn, stat_date, results, expected_counts, categories):
    actual_counts = (
        results[None]["article_count"],
        sum(row["article_count"] for company, row in results.items() if company is not None),
        len(results) - 1,
    )
    if actual_counts != expected_counts:
        raise RuntimeError(f"Input count mismatch: PostgreSQL={expected_counts} Spark={actual_counts}")
    for company, row in results.items():
        counts = row["category_counts"]
        count = row["article_count"]
        if (counts.keys() != set(categories) or sum(counts.values()) != count
                or any(type(value) is not int or value < 0 for value in counts.values())
                or (company is not None and count < 1)):
            raise RuntimeError(f"Invalid category or article counts for company {company}")
        for field, key in (("top_keywords", "keyword"), ("top_skills", "slug")):
            entries = row[field]
            if len(entries) > 10 or any(
                entry.keys() != {key, "count"} or not entry[key]
                or not 0 < entry["count"] <= count for entry in entries
            ):
                raise RuntimeError(f"Invalid {field} for company {company}")

    computed_at = datetime.now(timezone.utc)
    with conn.cursor() as cursor:
        cursor.execute("DELETE FROM news_stat_daily WHERE stat_date = %s", (stat_date,))
        cursor.executemany(
            INSERT,
            [
                (stat_date, company, row["article_count"], Jsonb(row["category_counts"]),
                 Jsonb(row["top_keywords"]), Jsonb(row["top_skills"]), computed_at)
                for company, row in results.items()
            ],
        )
        cursor.execute(
            """SELECT company_id, article_count, category_counts, top_keywords, top_skills
               FROM news_stat_daily WHERE stat_date = %s""",
            (stat_date,),
        )
        persisted = {
            company: dict(article_count=count, category_counts=categories,
                          top_keywords=keywords, top_skills=skills)
            for company, count, categories, keywords, skills in cursor
        }
        if persisted != results:
            raise RuntimeError("Persisted daily results differ from the Spark aggregates")
