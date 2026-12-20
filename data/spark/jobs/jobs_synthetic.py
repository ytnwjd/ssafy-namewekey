"""HDFS 합성 채용공고를 읽고 공통 정제 모듈을 적용한다."""

import argparse

from datetime import date

from pyspark.sql import SparkSession
from pyspark.sql import functions as F

from data.common.job_schema import validate_raw_payload
from data.common.job_dates import normalize_job_dates
from data.common.job_career import normalize_job_career
from data.common.job_skills import extract_job_skills


# 1. 정제 결과 스키마 정의
RESULT_SCHEMA = """
    posted_at STRING,
    deadline_at STRING,
    collected_at STRING,
    is_always_open BOOLEAN,
    date_status STRING,
    is_active BOOLEAN,
    general_listing_allowed BOOLEAN,
    reference_date STRING,
    experience_normalized STRING,
    career_type STRING,
    career_min INT,
    career_max INT,
    new_graduate_eligible BOOLEAN,
    required_skill_candidates ARRAY<STRING>,
    preferred_skill_candidates ARRAY<STRING>,
    review_required BOOLEAN,
    review_reasons ARRAY<STRING>,
    service_import_approved BOOLEAN
"""


# 2. 실행 인자 처리
def parse_args():
    parser = argparse.ArgumentParser()

    parser.add_argument("--input", required=True)
    parser.add_argument(
        "--reference-date",
        type=date.fromisoformat,
        required=True,
    )

    return parser.parse_args()


# 3. HDFS 원본 데이터 읽기
def read_jobs(spark, input_path):
    return (
        spark.read
        .option("mode", "FAILFAST")
        .json(input_path)
    )


# 4. 개별 공고 정제
def normalize_job(payload, reference_date):
    if payload is None:
        raise ValueError("Missing payload")

    raw = payload.asDict(recursive=True)

    validate_raw_payload(raw)

    dates = normalize_job_dates(
        raw,
        reference_date=reference_date,
    )

    career = normalize_job_career(raw)
    skills = extract_job_skills(raw["raw_text"])

    return {
        **dates,
        "experience_normalized": career["experience_normalized"],
        "career_type": career["career_type"],
        "career_min": career["career_min"],
        "career_max": career["career_max"],
        "new_graduate_eligible": career["new_graduate_eligible"],
        "required_skill_candidates": skills[
            "required_skill_candidates"
        ],
        "preferred_skill_candidates": skills[
            "preferred_skill_candidates"
        ],
        "review_required": skills["review_required"],
        "review_reasons": skills["review_reasons"],
        "service_import_approved": skills[
            "service_import_approved"
        ],
    }


# 5. Spark DataFrame에 정제 함수 적용
def transform_jobs(jobs, reference_date):
    normalize_udf = F.udf(
        lambda payload: normalize_job(payload, reference_date),
        RESULT_SCHEMA,
    )

    return (
        jobs.withColumn(
            "normalized",
            normalize_udf(F.col("payload")),
        )
        .select(
            "*",
            "normalized.*",
        )
        .drop("normalized")
    )


# 6. 정제 결과 확인
def inspect_jobs(jobs):
    print("===== JOB SUMMARY =====")

    jobs.agg(
        F.count("*").alias("total"),
        F.countDistinct("source", "source_id").alias("unique_jobs"),
        F.sum(F.col("is_active").cast("int")).alias("active"),
        F.sum(
            F.col("new_graduate_eligible").cast("int")
        ).alias("new_graduate_eligible"),
        F.sum(
            F.col("review_required").cast("int")
        ).alias("review_required"),
        F.sum(
            F.col("service_import_approved").cast("int")
        ).alias("service_import_approved"),
    ).show(truncate=False)

    print("===== DATE STATUS =====")

    jobs.groupBy("date_status").count().orderBy(
        "date_status"
    ).show(truncate=False)

    print("===== CAREER TYPE =====")

    jobs.groupBy("career_type").count().orderBy(
        "career_type"
    ).show(truncate=False)

    print("===== SAMPLE JOBS =====")

    jobs.select(
        "source_id",
        "payload.title",
        "date_status",
        "career_type",
        "required_skill_candidates",
        "preferred_skill_candidates",
    ).orderBy("source_id").show(10, truncate=False)


# 7. Spark 실행
def main():
    args = parse_args()

    spark = (
        SparkSession.builder
        .appName("wekey-synthetic-jobs")
        .config("spark.sql.session.timeZone", "Asia/Seoul")
        .getOrCreate()
    )

    spark.sparkContext.setLogLevel("WARN")

    try:
        jobs = read_jobs(spark, args.input)

        processed = transform_jobs(
            jobs,
            args.reference_date,
        ).cache()

        try:
            inspect_jobs(processed)
        finally:
            processed.unpersist()

        print("SPARK_JOB_NORMALIZATION_COMPLETE")

    finally:
        spark.stop()


if __name__ == "__main__":
    main()