"""Spark를 이용하여 사용자별 채용 공고 매칭 점수를 계산한다."""

import os

from datetime import datetime, timezone

from pyspark.sql import SparkSession
from pyspark.sql import functions as F



UPSERT_SCORE = """
INSERT INTO job_match_score (
    user_id,
    job_posting_id,
    score,
    matched_skill_slugs,
    missing_skill_slugs,
    is_role_matched,
    computed_at
)
VALUES (%s, %s, %s, %s, %s, %s, %s)
ON CONFLICT (user_id, job_posting_id)
DO UPDATE SET
    score = EXCLUDED.score,
    matched_skill_slugs = EXCLUDED.matched_skill_slugs,
    missing_skill_slugs = EXCLUDED.missing_skill_slugs,
    is_role_matched = EXCLUDED.is_role_matched,
    computed_at = EXCLUDED.computed_at
"""


def validate_database(cur):

    if os.environ.get("POSTGRES_HOST") != "wekey-sprint-service-pg":
        raise RuntimeError(
            "Only verification PostgreSQL host is allowed"
        )

    cur.execute("SELECT current_database()")

    if cur.fetchone()[0] != "wekey_verify":
        raise RuntimeError(
            "Only verification database is allowed"
        )


def read_data(spark, cur, query, schema, params=None):
    """PostgreSQL 조회 결과를 Spark DataFrame으로 변환한다."""

    cur.execute(query, params)

    return spark.createDataFrame(
        cur.fetchall(),
        schema=schema,
    )


def load_inputs(spark, computed_at):

    from storage.db import get_connection, transaction

    conn = get_connection()

    with transaction(conn) as cur:

        cur.execute(
            "SET TRANSACTION ISOLATION LEVEL REPEATABLE READ"
        )

        validate_database(cur)

        # 1. 테스트 사용자
        users = read_data(
            spark,
            cur,
            """
            SELECT u.id
            FROM app_user u
            JOIN class c ON c.id = u.class_id
            WHERE c.name = 'MATCH_TEST_CLASS'
              AND u.email LIKE 'match%@example.invalid'
            """,
            "user_id long",
        )

        # 2. 유효한 테스트 공고
        postings = read_data(
            spark,
            cur,
            """
            SELECT id, job_roles
            FROM job_posting
            WHERE source = 'work24'
              AND source_id LIKE 'FIXTURE%%'
              AND posted_at <= %s
              AND (
                  is_always_open = TRUE
                  OR deadline_at >= %s
              )
            """,
            "job_posting_id long, job_roles array<string>",
            (computed_at, computed_at),
        )

        # 3. 공고별 요구 스킬
        posting_skills = read_data(
            spark,
            cur,
            """
            SELECT
                jps.job_posting_id,
                s.slug,
                jps.is_required,
                jps.alternative_group
            FROM job_posting_skill jps
            JOIN skill s
                ON s.id = jps.skill_id
            JOIN job_posting jp
                ON jp.id = jps.job_posting_id
            WHERE jp.source = 'work24'
              AND jp.source_id LIKE 'FIXTURE%'
            """,
            """
            job_posting_id long,
            skill_slug string,
            is_required boolean,
            alternative_group int
            """,
        )

        # 4. 사용자별 보유 스킬
        user_skills = read_data(
            spark,
            cur,
            """
            SELECT
                us.user_id,
                s.slug,
                us.level
            FROM user_skill us
            JOIN skill s ON s.id = us.skill_id
            JOIN app_user u ON u.id = us.user_id
            JOIN class c ON c.id = u.class_id
            WHERE c.name = 'MATCH_TEST_CLASS'
              AND u.email LIKE 'match%@example.invalid'
            """,
            """
            user_id long,
            skill_slug string,
            level int
            """,
        )

        # 5. 사용자별 희망 직군
        desired_roles = read_data(
            spark,
            cur,
            """
            SELECT
                udr.user_id,
                jr.slug
            FROM user_desired_role udr
            JOIN job_role jr
                ON jr.id = udr.job_role_id
            JOIN app_user u
                ON u.id = udr.user_id
            JOIN class c
                ON c.id = u.class_id
            WHERE c.name = 'MATCH_TEST_CLASS'
              AND u.email LIKE 'match%@example.invalid'
            """,
            "user_id long, role_slug string",
        )

    return (
        users,
        postings,
        posting_skills,
        user_skills,
        desired_roles,
    )


def calculate_skill_scores(
    candidates,
    posting_skills,
    user_skills,
):

    # 1. 사용자와 공고별 요구 스킬 결합
    matched = candidates.select(
        "user_id",
        "job_posting_id",
    ).join(
        posting_skills,
        on="job_posting_id",
        how="left",
    )

    # 2. 사용자의 스킬 숙련도 결합
    matched = matched.join(
        user_skills,
        on=["user_id", "skill_slug"],
        how="left",
    ).fillna(
        {"level": 0}
    )

    if "alternative_group" not in matched.columns:
        matched = matched.withColumn("alternative_group", F.lit(None).cast("int"))
    matched = matched.withColumn(
        "requirement_key",
        F.when(
            F.col("alternative_group").isNotNull(),
            F.concat(F.lit("g:"), F.col("alternative_group").cast("string")),
        ).otherwise(F.concat(F.lit("s:"), F.col("skill_slug"))),
    ).withColumn(
        "skill_weight",
        F.when(F.col("skill_slug").isNull(), F.lit(0))
        .when(F.col("is_required"), F.lit(2))
        .otherwise(F.lit(1)),
    )
    groups = matched.groupBy("user_id", "job_posting_id", "requirement_key").agg(
        F.max("skill_weight").alias("weight"),
        F.max("level").alias("best_level"),
        F.min("skill_slug").alias("representative"),
        F.collect_set(F.when(F.col("level") > 0, F.col("skill_slug"))).alias("owned"),
    )
    scores = groups.groupBy("user_id", "job_posting_id").agg(
        F.sum("weight").alias("total_weight"),
        F.sum(F.col("weight") * F.col("best_level") / F.lit(2.0)).alias("matched_weight"),
        F.array_sort(F.array_distinct(F.flatten(F.collect_list("owned")))).alias(
            "matched_skill_slugs"
        ),
        F.array_sort(
            F.collect_set(F.when(F.col("best_level") == 0, F.col("representative")))
        ).alias("missing_skill_slugs"),
    )

    # 6. 스킬 점수 계산
    return scores.withColumn(
        "skill_score",
        F.when(
            F.col("total_weight") > 0,
            F.lit(80.0)
            * F.col("matched_weight")
            / F.col("total_weight"),
        ).otherwise(
            F.lit(0.0),
        ),
    )


def calculate_role_scores(
    candidates,
    desired_roles,
):

    roles = desired_roles.groupBy(
        "user_id",
    ).agg(
        F.collect_set("role_slug").alias(
            "desired_roles"
        )
    )

    matched = candidates.join(
        roles,
        on="user_id",
        how="left",
    )

    matched = matched.withColumn(
        "desired_roles",
        F.coalesce(
            F.col("desired_roles"),
            F.array().cast("array<string>"),
        ),
    )

    matched = matched.withColumn(
        "is_role_matched",
        F.coalesce(
            F.arrays_overlap(
                F.col("job_roles"),
                F.col("desired_roles"),
            ),
            F.lit(False),
        ),
    )

    return matched.select(
        "user_id",
        "job_posting_id",
        "is_role_matched",
    )


def calculate_scores(
    users,
    postings,
    posting_skills,
    user_skills,
    desired_roles,
):

    # 1. 사용자 × 공고 조합 생성
    candidates = users.crossJoin(
        postings
    )

    # 2. 스킬 점수 계산
    skill_scores = calculate_skill_scores(
        candidates,
        posting_skills,
        user_skills,
    )

    # 3. 직군 일치 여부 계산
    role_scores = calculate_role_scores(
        candidates,
        desired_roles,
    )

    # 4. 스킬 점수와 직군 점수 결합
    scores = skill_scores.join(
        role_scores,
        on=["user_id", "job_posting_id"],
        how="inner",
    )

    scores = scores.withColumn(
        "role_score",
        F.when(
            F.col("is_role_matched"),
            F.lit(20),
        ).otherwise(
            F.lit(0),
        ),
    )

    # 5. 최종 점수 계산
    return scores.withColumn(
        "score",
        F.round(
            F.col("skill_score")
            + F.col("role_score"),
            0,
        ).cast("int"),
    )


def save_scores(scores, computed_at):

    from storage.db import get_connection, transaction

    conn = get_connection()

    saved_count = 0

    with transaction(conn) as cur:

        validate_database(cur)

        # 유효 기간이 종료된 테스트 공고의 점수 제거
        cur.execute(
            """
            DELETE FROM job_match_score jms
            USING job_posting jp, app_user u, class c
            WHERE jms.job_posting_id = jp.id
              AND jms.user_id = u.id
              AND u.class_id = c.id
              AND c.name = 'MATCH_TEST_CLASS'
              AND u.email LIKE 'match%%@example.invalid'
              AND jp.source = 'work24'
              AND jp.source_id LIKE 'FIXTURE%%'
              AND (
                  jp.posted_at > %s
                  OR (
                      jp.is_always_open = FALSE
                      AND (
                          jp.deadline_at IS NULL
                          OR jp.deadline_at < %s
                      )
                  )
              )
            """,
            (computed_at, computed_at),
        )

        # 사용자별 매칭 점수 저장
        for row in scores.toLocalIterator():

            cur.execute(
                UPSERT_SCORE,
                (
                    row.user_id,
                    row.job_posting_id,
                    row.score,
                    row.matched_skill_slugs,
                    row.missing_skill_slugs,
                    row.is_role_matched,
                    computed_at,
                ),
            )

            saved_count += 1

    return saved_count


def main():

    computed_at = datetime.now(
        timezone.utc
    )

    spark = (
        SparkSession.builder
        .appName("jobs_match_daily")
        .config(
            "spark.sql.session.timeZone",
            "UTC",
        )
        .getOrCreate()
    )

    try:

        # 1. PostgreSQL 데이터 조회
        inputs = load_inputs(
            spark,
            computed_at,
        )

        users, postings = inputs[:2]

        user_count = users.count()
        posting_count = postings.count()

        expected_count = (
            user_count * posting_count
        )

        # 2. 매칭 점수 계산
        scores = calculate_scores(
            *inputs
        ).cache()

        score_count = scores.count()

        # 3. 결과 검증
        if score_count != expected_count:
            raise RuntimeError(
                "Unexpected score count"
            )

        invalid_count = scores.where(
            F.col("score").isNull()
            | (F.col("score") < 0)
            | (F.col("score") > 100)
        ).count()

        if invalid_count:
            raise RuntimeError(
                "Invalid match score"
            )

        scores.select(
            "user_id",
            "job_posting_id",
            "score",
            "matched_skill_slugs",
            "missing_skill_slugs",
            "is_role_matched",
        ).orderBy(
            "user_id",
            "job_posting_id",
        ).show(
            100,
            truncate=False,
        )

        # 4. PostgreSQL 적재
        saved_count = save_scores(
            scores,
            computed_at,
        )

        # 5. 결과 출력
        print(f"USER_COUNT: {user_count}")
        print(f"POSTING_COUNT: {posting_count}")
        print(f"EXPECTED_COUNT: {expected_count}")
        print(f"SCORE_COUNT: {score_count}")
        print(f"SAVED_COUNT: {saved_count}")
        print("JOBS_MATCH_SUCCESS", flush=True)

        scores.unpersist()

    finally:
        spark.stop()


if __name__ == "__main__":
    main()