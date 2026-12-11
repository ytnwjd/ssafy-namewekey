"""HDFS 채용 공고 원본을 정제하고 요구 기술을 추출한다."""

import argparse
import os

from datetime import date

from pyspark.sql import SparkSession, Window, functions as F
from pyspark.sql.types import (
    StructType,
    StructField,
    StringType,
    IntegerType,
    BooleanType,
)

from news_daily import load_skills


# 원본 데이터 스키마
RAW_SCHEMA = StructType([
    StructField("schema_version", IntegerType()),
    StructField("source", StringType()),
    StructField("source_id", StringType()),
    StructField("is_fixture", BooleanType()),
    StructField("collected_at", StringType()),

    StructField("payload", StructType([
        StructField("wantedAuthNo", StringType()),
        StructField("company", StringType()),
        StructField("title", StringType()),
        StructField("region", StringType()),
        StructField("career", StringType()),
        StructField("salTpNm", StringType()),
        StructField("sal", StringType()),
        StructField("regDt", StringType()),
        StructField("closeDt", StringType()),
        StructField("wantedInfoUrl", StringType()),
    ])),
])


def parse_args():

    parser = argparse.ArgumentParser(
        description=__doc__,
        allow_abbrev=False,
    )

    parser.add_argument(
        "--run-date",
        required=True,
    )

    parser.add_argument(
        "--source",
        choices=["fixture", "work24"],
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


def read_jobs(spark, input_path):
    """HDFS에서 JSONL 데이터를 읽는다."""

    return (
        spark.read
        .schema(RAW_SCHEMA)
        .option("mode", "FAILFAST")
        .json(input_path)
    )


def validate_jobs(jobs, is_fixture):
    """필수 필드 및 데이터 출처를 검증한다."""

    invalid = jobs.where(
        F.col("schema_version").isNull()
        | (F.col("schema_version") != 1)
        | F.col("source").isNull()
        | (F.col("source") != "work24")
        | F.col("source_id").isNull()
        | (F.trim("source_id") == "")
        | F.col("payload.wantedAuthNo").isNull()
        | (
            F.col("source_id")
            != F.col("payload.wantedAuthNo")
        )
        | F.col("payload.title").isNull()
        | (F.trim("payload.title") == "")
        | F.col("payload.company").isNull()
        | (F.trim("payload.company") == "")
        | F.col("is_fixture").isNull()
        | (F.col("is_fixture") != is_fixture)
        | F.to_timestamp("collected_at").isNull()
    )

    invalid_count = invalid.count()

    if invalid_count:
        raise ValueError(
            f"Invalid job records: {invalid_count}"
        )


def clean_jobs(jobs):
    """필드를 정제하고 날짜 형식을 변환한다."""

    return jobs.select(
        F.trim("source").alias("source"),

        F.trim("source_id").alias("source_id"),

        F.col("is_fixture"),

        F.to_timestamp(
            "collected_at"
        ).alias("collected_at"),

        F.trim(
            "payload.company"
        ).alias("company_name"),

        F.trim(
            "payload.title"
        ).alias("title"),

        F.trim(
            "payload.region"
        ).alias("region"),

        F.trim(
            "payload.career"
        ).alias("career"),

        F.trim(
            "payload.salTpNm"
        ).alias("salary_type"),

        F.trim(
            "payload.sal"
        ).alias("salary"),

        F.to_date(
            F.trim("payload.regDt"),
            "yy-MM-dd",
        ).alias("posted_date"),

        F.to_date(
            F.trim("payload.closeDt"),
            "yy-MM-dd",
        ).alias("deadline"),

        F.trim(
            "payload.wantedInfoUrl"
        ).alias("url"),
    )


def deduplicate_jobs(jobs):
    """수집처와 공고 ID를 기준으로 중복을 제거한다."""

    ranking = Window.partitionBy(
        "source",
        "source_id",
    ).orderBy(
        F.col("collected_at").desc(),
        F.to_json(
            F.struct(*jobs.columns)
        ).desc(),
    )

    return (
        jobs.withColumn(
            "row_number",
            F.row_number().over(ranking),
        )
        .where(F.col("row_number") == 1)
        .drop("row_number")
    )


def extract_skills(jobs, skills):
    """기존 기술 사전을 이용하여 기술 slug를 추출한다."""

    if not skills:
        raise ValueError("Skill dictionary is empty")

    text = F.coalesce(
        F.col("title"),
        F.lit(""),
    )

    matched_skills = F.array(*(
        F.when(
            text.rlike(pattern),
            F.lit(slug),
        )
        for slug, pattern in skills.items()
    )).cast("array<string>")

    return jobs.withColumn(
        "required_skills",
        F.array_sort(
            F.array_distinct(
                F.filter(
                    matched_skills,
                    lambda skill: skill.isNotNull(),
                )
            )
        ),
    )


def save_jobs(jobs, output_path):
    """정제 데이터를 Parquet 형식으로 저장한다."""

    (
        jobs.write
        .mode("overwrite")
        .parquet(output_path)
    )


def main():

    args = parse_args()

    hdfs_uri = os.environ.get(
        "HDFS_URI",
        "hdfs://namenode:8020",
    ).rstrip("/")

    skills_path = os.environ.get(
        "NEWS_BATCH_SKILLS_PATH",
        "/opt/news-batch/config/skills.yaml",
    )

    is_fixture = args.source == "fixture"

    root = "/test" if is_fixture else ""

    partition = (
        f"source=work24/"
        f"collected_date={args.run_date}"
    )

    input_path = (
        f"{hdfs_uri}{root}/raw/jobs/"
        f"{partition}/jobs.jsonl"
    )

    output_path = (
        f"{hdfs_uri}{root}/processed/jobs/"
        f"{partition}"
    )

    skills = load_skills(skills_path)

    spark = (
        SparkSession.builder
        .appName("jobs_daily")
        .config("spark.sql.session.timeZone", "UTC")
        .config("spark.hadoop.dfs.replication", "1")
        .getOrCreate()
    )

    try:

        # 1. 원본 데이터 읽기
        raw_jobs = read_jobs(
            spark,
            input_path,
        ).cache()

        input_count = raw_jobs.count()

        # 2. 데이터 검증
        validate_jobs(raw_jobs, is_fixture)

        # 3. 데이터 정제
        cleaned_jobs = clean_jobs(raw_jobs)

        # 4. 중복 제거
        unique_jobs = deduplicate_jobs(cleaned_jobs)

        # 5. 요구 기술 추출
        processed_jobs = extract_skills(
            unique_jobs,
            skills,
        ).cache()

        output_count = processed_jobs.count()

        # 6. 처리 결과 확인
        processed_jobs.select(
            "source_id",
            "title",
            "region",
            "required_skills",
        ).orderBy("source_id").show(
            100,
            truncate=False,
        )

        # 7. HDFS Parquet 저장
        save_jobs(
            processed_jobs,
            output_path,
        )

        # 8. 저장 결과 재조회
        saved_jobs = spark.read.parquet(output_path)

        saved_count = saved_jobs.count()

        if saved_count != output_count:
            raise RuntimeError(
                "Saved record count mismatch"
            )

        print(f"INPUT_COUNT: {input_count}", flush=True)
        print(f"OUTPUT_COUNT: {output_count}", flush=True)

        print(
            f"DUPLICATE_COUNT: {input_count - output_count}",
            flush=True,
        )

        print(f"SAVED_COUNT: {saved_count}", flush=True)
        print(f"HDFS_PATH: {output_path}", flush=True)
        print("JOBS_PROCESSING_SUCCESS", flush=True)

        raw_jobs.unpersist()
        processed_jobs.unpersist()

    finally:
        spark.stop()


if __name__ == "__main__":
    main()
