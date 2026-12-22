"""정제된 채용공고에 Spark ML 모델을 적용한다."""

import argparse

import json
from pathlib import Path
from urllib.parse import urlparse

from pyspark.ml import PipelineModel
from pyspark.sql import SparkSession
from pyspark.sql import functions as F


# 1. 실행 설정
def parse_args():
    parser = argparse.ArgumentParser()

    parser.add_argument("--input", required=True)
    parser.add_argument("--output", required=True)
    parser.add_argument("--model", required=True)
    parser.add_argument("--model-version", required=True)

    return parser.parse_args()


# 2. 모델 입력 특성 생성
def build_features(jobs):
    empty = F.expr("CAST(array() AS ARRAY<STRING>)")

    model_tokens = (
        F.col("model_skill_candidates")
        if "model_skill_candidates" in jobs.columns
        else F.array_union(
            F.coalesce(F.col("required_skill_candidates"), empty),
            F.coalesce(F.col("preferred_skill_candidates"), empty),
        )
    )

    return jobs.withColumn(
        "tokens",
        F.array_sort(F.coalesce(model_tokens, empty)),
    )


# 3. 저장된 모델을 불러와 추론
def predict_jobs(spark, jobs, args):
    root = Path(urlparse(args.model).path)
    meta = json.loads((root / "role_model.json").read_text(encoding="utf8"))
    model = PipelineModel.load(args.model)
    if (model.uid != meta["uid"] or meta["version"] != args.model_version
            or model.stages[-1].numClasses != len(meta["roles"])):
        raise ValueError("Incompatible model metadata")
    predictions = model.transform(build_features(jobs))
    vocab = F.array(*[F.lit(value) for value in model.stages[0].vocabulary])
    known = F.size(F.array_intersect("tokens", vocab)) > 0
    labels = F.array(*[F.lit(value) for value in meta["roles"]])

    return (
        predictions
        .withColumn(
            "prediction_status",
            F.when(
                ~known,
                F.lit("insufficient_features"),
            ).otherwise(F.lit("predicted")),
        )
        .withColumn(
            "prediction_index",
            F.when(
                known,
                F.col("prediction").cast("int"),
            ),
        )
        .withColumn(
            "model_version",
            F.lit(args.model_version),
        )
        .withColumn(
            "model_uid",
            F.lit(model.uid),
        )
        .withColumn(
            "predicted_role",
            F.when(known, F.element_at(labels, F.col("prediction_index") + 1)),
        )
        .withColumn(
            "service_import_approved",
            F.lit(False),
        )
        .drop(
            "raw_features",
            "features",
            "rawPrediction",
            "probability",
            "prediction",
        )
    )


# 4. 실행 및 결과 저장
def main():
    args = parse_args()

    spark = (
        SparkSession.builder
        .appName("wekey-job-role-prediction")
        .config("spark.sql.session.timeZone", "Asia/Seoul")
        .getOrCreate()
    )

    spark.sparkContext.setLogLevel("WARN")

    try:
        jobs = spark.read.parquet(args.input)

        result = predict_jobs(
            spark,
            jobs,
            args,
        ).cache()

        try:
            total = result.count()

            if total == 0:
                raise ValueError("Empty prediction batch")

            print("TOTAL_JOBS:", total)

            result.groupBy(
                "prediction_status",
                "prediction_index",
            ).count().show(truncate=False)

            (
                result.write
                .mode("errorifexists")
                .option("compression", "snappy")
                .parquet(args.output)
            )

            saved_count = spark.read.parquet(
                args.output
            ).count()

            if saved_count != total:
                raise ValueError("Prediction count mismatch")

            print("SAVED_COUNT:", saved_count)
            print("OUTPUT_PATH:", args.output)
            print("SERVICE_IMPORT_APPROVED: false")
            print("JOB_PREDICTION_COMPLETE")

        finally:
            result.unpersist()

    finally:
        spark.stop()


if __name__ == "__main__":
    main()
