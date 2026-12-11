"""HDFS 정제 채용 공고를 PostgreSQL에 적재한다."""

import argparse
import os

from datetime import date, datetime, time
from zoneinfo import ZoneInfo

from pyspark.sql import SparkSession

from storage.db import get_connection, transaction


KST = ZoneInfo("Asia/Seoul")

CAREER_TYPES = {
    "신입": "new",
    "경력": "experienced",
    "경력무관": "any",
    "무관": "any",
}

# Fixture 검증용 임시 직군 분류 규칙
ROLE_KEYWORDS = {
    "backend": ["백엔드", "backend"],
    "frontend": ["프론트엔드", "frontend"],
    "mobile": ["모바일", "mobile"],
    "data": ["데이터", "data engineer"],
    "ai": ["ai 엔지니어", "인공지능"],
    "devops": ["devops", "데브옵스"],
}


UPSERT_JOB = """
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
    '',
    %(keywords)s,
    ARRAY[]::text[],
    %(job_roles)s,
    %(location)s,
    %(career_type)s,
    '',
    '',
    %(salary_text)s,
    %(posted_at)s,
    %(deadline_at)s,
    FALSE,
    NOW(),
    NOW()
)
ON CONFLICT (source, source_id)
DO UPDATE SET
    url = EXCLUDED.url,
    company_name_raw = EXCLUDED.company_name_raw,
    title = EXCLUDED.title,
    keywords = EXCLUDED.keywords,
    job_roles = EXCLUDED.job_roles,
    location = EXCLUDED.location,
    career_type = EXCLUDED.career_type,
    salary_text = EXCLUDED.salary_text,
    posted_at = EXCLUDED.posted_at,
    deadline_at = EXCLUDED.deadline_at,
    updated_at = NOW()
RETURNING id
"""


UPSERT_JOB_SKILL = """
INSERT INTO job_posting_skill (
    job_posting_id,
    skill_id,
    is_required
)
VALUES (%s, %s, FALSE)
ON CONFLICT (job_posting_id, skill_id)
DO NOTHING
"""


def parse_args():

    parser = argparse.ArgumentParser(
        description=__doc__,
        allow_abbrev=False,
    )

    parser.add_argument(
        "--run-date",
        required=True,
    )

    # 현재는 격리된 Fixture 검증만 허용한다.
    parser.add_argument(
        "--source",
        choices=["fixture"],
        default="fixture",
    )

    args = parser.parse_args()

    try:
        parsed_date = date.fromisoformat(args.run_date)

        if parsed_date.isoformat() != args.run_date:
            raise ValueError("Invalid date format")

    except ValueError:
        parser.error("--run-date must be YYYY-MM-DD")

    return args


def validate_database(cur):
    """Fixture가 운영 DB에 적재되지 않도록 검증한다."""

    cur.execute("SELECT current_database()")

    database_name = cur.fetchone()[0]

    if database_name != "wekey_verify":
        raise RuntimeError(
            f"Fixture loading is not allowed: {database_name}"
        )


def load_skill_ids(cur):
    """스킬 slug와 PK 매핑을 조회한다."""

    cur.execute("""
        SELECT slug, id
        FROM skill
    """)

    return dict(cur.fetchall())


def load_job_roles(cur):
    """등록된 직군 slug를 조회한다."""

    cur.execute("""
        SELECT slug
        FROM job_role
    """)

    return {
        row[0]
        for row in cur.fetchall()
    }


def classify_roles(title, valid_roles):
    """공고 제목을 기준으로 임시 직군을 분류한다."""

    normalized_title = title.casefold()

    matched_roles = []

    for role, keywords in ROLE_KEYWORDS.items():

        if role not in valid_roles:
            continue

        if any(
            keyword.casefold() in normalized_title
            for keyword in keywords
        ):
            matched_roles.append(role)

    return sorted(matched_roles)


def validate_job(row, skill_ids):
    """DB 저장에 필요한 필드를 검증한다."""

    if row.is_fixture is not True:
        raise ValueError("Only fixture records are allowed")

    if row.source != "work24":
        raise ValueError("Unsupported source")

    required_fields = {
        "source_id": row.source_id,
        "url": row.url,
        "company_name": row.company_name,
        "title": row.title,
        "posted_date": row.posted_date,
        "deadline": row.deadline,
    }

    for field, value in required_fields.items():

        if value is None or value == "":
            raise ValueError(
                f"{row.source_id}: missing {field}"
            )

    if row.career not in CAREER_TYPES:
        raise ValueError(
            f"{row.source_id}: unsupported career {row.career}"
        )

    if row.deadline < row.posted_date:
        raise ValueError(
            f"{row.source_id}: invalid deadline"
        )

    if row.required_skills is None:
        raise ValueError(
            f"{row.source_id}: missing skill array"
        )

    unknown_skills = (
        set(row.required_skills) - skill_ids.keys()
    )

    if unknown_skills:
        raise ValueError(
            f"{row.source_id}: unknown skills "
            f"{sorted(unknown_skills)}"
        )


def build_job_params(row, valid_roles):
    """Spark 데이터를 DB 컬럼 형식으로 변환한다."""

    posted_at = datetime.combine(
        row.posted_date,
        time.min,
        tzinfo=KST,
    )

    deadline_at = datetime.combine(
        row.deadline,
        time.max,
        tzinfo=KST,
    )

    return {
        "source": row.source,
        "source_id": row.source_id,
        "url": row.url,
        "company_name_raw": row.company_name,
        "title": row.title,
        "keywords": sorted(set(row.required_skills)),
        "job_roles": classify_roles(
            row.title,
            valid_roles,
        ),
        "location": row.region or "",
        "career_type": CAREER_TYPES[row.career],
        "salary_text": row.salary or "",
        "posted_at": posted_at,
        "deadline_at": deadline_at,
    }


def save_job(cur, params):
    """채용 공고를 UPSERT하고 PK를 반환한다."""

    cur.execute(
        UPSERT_JOB,
        params,
    )

    return cur.fetchone()[0]


def sync_job_skills(cur, job_id, slugs, skill_ids):
    """공고에 연결된 스킬 관계를 동기화한다."""

    target_ids = sorted({
        skill_ids[slug]
        for slug in slugs
    })

    # 현재 추출 결과에 존재하지 않는 관계만 제거한다.
    cur.execute("""
        DELETE FROM job_posting_skill
        WHERE job_posting_id = %s
          AND NOT (
              skill_id = ANY(%s::bigint[])
          )
    """, (
        job_id,
        target_ids,
    ))

    # 기존 관계는 유지하고 신규 관계만 추가한다.
    for skill_id in target_ids:

        cur.execute(
            UPSERT_JOB_SKILL,
            (job_id, skill_id),
        )

    return len(target_ids)


def save_jobs(jobs):
    """공고와 스킬 관계를 하나의 트랜잭션으로 저장한다."""

    if os.environ.get("POSTGRES_HOST") != "wekey-sprint-service-pg":
        raise RuntimeError(
            "Fixture loading requires the isolated PostgreSQL host"
        )

    conn = get_connection()

    job_count = 0
    relation_count = 0

    seen_keys = set()

    with transaction(conn) as cur:

        validate_database(cur)

        skill_ids = load_skill_ids(cur)
        valid_roles = load_job_roles(cur)

        if not skill_ids:
            raise RuntimeError("Skill dictionary is empty")

        if not valid_roles:
            raise RuntimeError("Job roles are empty")

        for row in jobs.toLocalIterator():

            validate_job(
                row,
                skill_ids,
            )

            key = (
                row.source,
                row.source_id,
            )

            if key in seen_keys:
                raise ValueError(
                    f"Duplicate posting: {key}"
                )

            seen_keys.add(key)

            params = build_job_params(
                row,
                valid_roles,
            )

            job_id = save_job(
                cur,
                params,
            )

            relation_count += sync_job_skills(
                cur,
                job_id,
                row.required_skills,
                skill_ids,
            )

            job_count += 1

    # 트랜잭션이 성공적으로 Commit된 이후에만 반환한다.
    return job_count, relation_count


def main():

    args = parse_args()

    hdfs_uri = os.environ.get(
        "HDFS_URI",
        "hdfs://namenode:8020",
    ).rstrip("/")

    input_path = (
        f"{hdfs_uri}/test/processed/jobs/"
        f"source=work24/"
        f"collected_date={args.run_date}"
    )

    spark = (
        SparkSession.builder
        .appName("jobs_daily_db")
        .config(
            "spark.sql.session.timeZone",
            "UTC",
        )
        .getOrCreate()
    )

    try:

        # 1. HDFS 정제 데이터 조회
        jobs = spark.read.parquet(
            input_path
        ).cache()

        input_count = jobs.count()

        # 2. PostgreSQL 적재
        job_count, relation_count = save_jobs(
            jobs
        )

        # 3. 처리 결과 출력
        print(
            f"INPUT_COUNT: {input_count}",
            flush=True,
        )

        print(
            f"JOB_COUNT: {job_count}",
            flush=True,
        )

        print(
            f"SKILL_RELATION_COUNT: {relation_count}",
            flush=True,
        )

        print(
            "JOBS_DB_LOAD_SUCCESS",
            flush=True,
        )

        jobs.unpersist()

    finally:
        spark.stop()


if __name__ == "__main__":
    main()