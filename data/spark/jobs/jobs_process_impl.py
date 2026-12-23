"""Wanted 채용공고 정제 구현."""

import argparse

from datetime import date

from pyspark.sql import SparkSession
from pyspark.sql import functions as F

from data.common.job_schema import validate_raw_payload
from data.common.job_dates import normalize_job_dates
from data.common.job_career import normalize_job_career
from data.common.job_skills import (
    extract_job_skills,
    extract_keyword_skills,
)
from data.common.job_dates import JobDateError
from data.common.job_career import JobCareerError

import re
from uuid import uuid4
from collections import Counter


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
    alternative_skill_groups ARRAY<STRUCT<skills:ARRAY<STRING>,is_required:BOOLEAN>>,
    model_skill_candidates ARRAY<STRING>,
    review_required BOOLEAN,
    review_reasons ARRAY<STRING>,
    posting_import_allowed BOOLEAN,
    posting_review_required BOOLEAN,
    skill_review_required BOOLEAN,
    normalization_review_required BOOLEAN,
    service_import_approved BOOLEAN,
    normalization_status STRING,
    normalization_error STRING,
    collection_timezone_status STRING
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

    parser.add_argument(
        "--save",
        action="store_true",
        help="정제 결과를 HDFS에 Parquet으로 저장한다.",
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

    if raw["source"] != "wanted":
        raise ValueError("UNSUPPORTED_SOURCE")

    date_errors = []
    career_errors = []

    try:
        dates = normalize_job_dates(
            raw,
            reference_date=reference_date,
            allow_unknown_collection_timezone=True,
        )
    except JobDateError as error:
        date_errors.append(str(error))
        dates = {
            "posted_at": None,
            "deadline_at": None,
            "collected_at": None,
            "collection_timezone_status": "unknown",
            "is_always_open": None,
            "date_status": "review_required",
            "is_active": False,
            "general_listing_allowed": False,
            "reference_date": reference_date.isoformat(),
        }

    try:
        career = normalize_job_career(raw)
    except JobCareerError as error:
        career_errors.append(str(error))
        career = {
            "experience_normalized": None,
            "career_type": None,
            "career_min": None,
            "career_max": None,
            "new_graduate_eligible": None,
        }

    skills = extract_job_skills(raw["raw_text"])
    raw_text_skills = set(
        skills["detected_required_skills"]
        + skills["detected_preferred_skills"]
    )
    keyword_skills = set(extract_keyword_skills(raw.get("keywords")))
    skill_review_reasons = list(skills["review_reasons"])
    review_reasons = list(skill_review_reasons)

    if dates["collection_timezone_status"] == "unknown":
        review_reasons.append("COLLECTION_TIMEZONE_UNKNOWN")

    review_reasons.extend(date_errors)
    review_reasons.extend(career_errors)
    review_reasons = sorted(set(review_reasons))
    posting_import_allowed = not date_errors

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
        "alternative_skill_groups": skills["alternative_skill_groups"],
        # ML 특성은 서비스용 관계 후보와 분리한다. 구역 검토로 인해
        # 관계 후보가 보류되어도 Wanted 원본 keywords를 잃지 않는다.
        "model_skill_candidates": sorted(raw_text_skills | keyword_skills),
        # review_required는 전체 품질 검토 신호로 유지한다. Importer는
        # posting_import_allowed를 사용해 공고 적재 가능성과 기술 검토를 분리한다.
        "review_required": bool(review_reasons),
        "review_reasons": review_reasons,
        "posting_import_allowed": posting_import_allowed,
        "posting_review_required": not posting_import_allowed,
        "skill_review_required": bool(skill_review_reasons),
        "normalization_review_required": bool(career_errors),
        "service_import_approved": False,
        "normalization_status": (
            "review_required" if review_reasons else "normalized"
        ),
        "normalization_error": "|".join(date_errors + career_errors) or None,
        "collection_timezone_status": dates[
            "collection_timezone_status"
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


# 7. 정제 결과 저장 경로 생성
def build_output_path(input_path, reference_date):
    pattern = (
        r"(hdfs://[^/]+)/raw/jobs/"
        r"source=wanted/"
        r"collected_date=(\d{4}-\d{2}-\d{2})/"
        r"batch_id=(\d{8}T\d{6}Z)/jobs\.jsonl"
    )

    match = re.fullmatch(pattern, input_path)

    if match is None:
        raise ValueError("Invalid Wanted Raw input path")

    hdfs_uri, collected_date, batch_id = match.groups()

    date.fromisoformat(collected_date)

    return (
        f"{hdfs_uri}/processed/jobs/"
        f"source=wanted/"
        f"collected_date={collected_date}/"
        f"batch_id={batch_id}/"
        f"reference_date={reference_date.isoformat()}"
    )


# 8. Parquet 저장 및 재조회 검증
def save_jobs(spark, jobs, output_path):
    jvm = spark._jvm
    conf = spark._jsc.hadoopConfiguration()
    path_class = jvm.org.apache.hadoop.fs.Path

    final_path = path_class(output_path)
    fs = final_path.getFileSystem(conf)

    # 기존 정제 배치는 덮어쓰지 않는다.
    if fs.exists(final_path):
        raise FileExistsError(
            f"Processed batch already exists: {output_path}"
        )

    temporary_path = (
        f"{output_path.rsplit('/', 1)[0]}/"
        f".tmp-{uuid4().hex}"
    )

    print("===== PARQUET WRITE =====")
    print("OUTPUT_PATH:", output_path)

    expected_count = jobs.count()

    if expected_count == 0:
        raise ValueError("Empty processed batch")

    temporary = path_class(temporary_path)

    try:
        # 임시 경로에 먼저 저장한다.
        (
            jobs.write
            .mode("errorifexists")
            .option("compression", "snappy")
            .parquet(temporary_path)
        )

        # 저장된 데이터를 다시 읽는다.
        saved = spark.read.parquet(
	    f"{temporary_path}/part-*.parquet"
	)

        actual_count = saved.count()

        print("EXPECTED_COUNT:", expected_count)
        print("ACTUAL_COUNT:", actual_count)

        if expected_count != actual_count:
            raise ValueError("Parquet row count mismatch")

        # 컬럼 이름과 데이터 타입을 비교한다.
        if jobs.dtypes != saved.dtypes:
            raise ValueError("Parquet schema mismatch")

        print("SCHEMA_CHECK: PASS")

	# 공고 식별자와 중복 횟수를 비교한다.
        print("KEY_CHECK: START", flush=True)

        keys = ["source", "source_id"]

        # 드라이버 메모리 보호를 위한 현재 데모 배치 제한
        if expected_count > 10000:
            raise ValueError("Batch exceeds local key check limit")

        print("ORIGINAL_KEYS: START", flush=True)

        original_keys = Counter(
            (row["source"], row["source_id"])
            for row in jobs.select(*keys).collect()
        )

        print("ORIGINAL_KEYS:", len(original_keys), flush=True)

        print("SAVED_KEYS: START", flush=True)

        saved_keys = Counter(
            (row["source"], row["source_id"])
            for row in saved.select(*keys).collect()
        )

        print("SAVED_KEYS:", len(saved_keys), flush=True)

        if original_keys != saved_keys:
            raise ValueError("Parquet job key mismatch")

        print("KEY_CHECK: PASS", flush=True)
        print("FINALIZE: START", flush=True)

        # 검증에 성공한 결과만 최종 경로로 이동한다.
        context = jvm.org.apache.hadoop.fs.FileContext.getFileContext(
            final_path.toUri(),
            conf,
        )

        rename = jvm.org.apache.hadoop.fs.Options.Rename
        options = spark.sparkContext._gateway.new_array(rename, 1)
        options[0] = rename.NONE

        context.rename(temporary, final_path, options)

        print("PARQUET_FINALIZED:", output_path)

    finally:
        # 이번 실행에서 사용한 임시 경로만 정리한다.
        if fs.exists(temporary):
            fs.delete(temporary, True)

    print("PARQUET_SAVE_COMPLETE")


# 9. Spark 실행
def main():
    args = parse_args()

    spark = (
        SparkSession.builder
        .appName("wekey-wanted-jobs-process")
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

            if args.save:
                output_path = build_output_path(
                    args.input,
                    args.reference_date,
                )

                save_jobs(
                    spark,
                    processed,
                    output_path,
                )

        finally:
            processed.unpersist()

        print("SPARK_JOB_NORMALIZATION_COMPLETE")

    finally:
        spark.stop()


if __name__ == "__main__":
    main()
