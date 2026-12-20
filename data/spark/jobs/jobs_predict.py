"""정제된 채용공고에 Spark ML 모델을 적용한다."""

import argparse

from pyspark.sql import DataFrame, SparkSession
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

    return jobs.withColumn(
        "tokens",
        F.array_sort(
            F.array_union(
                F.coalesce(
                    F.col("required_skill_candidates"),
                    empty,
                ),
                F.coalesce(
                    F.col("preferred_skill_candidates"),
                    empty,
                ),
            )
        ),
    )


# 3. 저장된 모델을 불러와 추론
def predict_jobs(spark, jobs, args):
    model = (
        spark._jvm.org.apache.spark.ml
        .PipelineModel.load(args.model)
    )

    stages = model.stages()
    classifier = stages[len(stages) - 1]

    print("MODEL_UID:", model.uid())
    print("NUM_CLASSES:", classifier.numClasses())

    features = build_features(jobs)

    predictions = DataFrame(
        model.transform(features._jdf),
        spark,
    )

    # 테스트 모델의 결과는 서비스 직군으로 확정하지 않는다.
    return (
        predictions
        .withColumn(
            "prediction_status",
            F.when(
                F.size("tokens") == 0,
                F.lit("insufficient_features"),
            ).otherwise(F.lit("smoke_test")),
        )
        .withColumn(
            "prediction_index",
            F.when(
                F.size("tokens") > 0,
                F.col("prediction").cast("int"),
            ),
        )
        .withColumn(
            "model_version",
            F.lit(args.model_version),
        )
        .withColumn(
            "model_uid",
            F.lit(model.uid()),
        )
        .withColumn(
            "predicted_role",
            F.lit(None).cast("string"),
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
