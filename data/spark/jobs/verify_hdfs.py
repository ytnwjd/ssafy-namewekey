
import os

from pyspark.sql import SparkSession


def main():
    hdfs_uri = os.environ.get(
        "HDFS_URI",
        "hdfs://namenode:8020"
    )

    spark = (
        SparkSession.builder
        .appName("HDFSIntegrationVerification")
	.config("spark.hadoop.dfs.replication", "1")
        .getOrCreate()
    )

    try:
        # 1. 기존 HDFS 파일 읽기
        input_path = f"{hdfs_uri}/verification/hdfs-test.txt"

        df = spark.read.text(input_path)

        df.show(truncate=False)

        assert df.count() == 1
        assert df.first()["value"] == "HDFS_WRITE_READ_TEST"

        # 2. Spark 처리 결과 생성
        result = spark.createDataFrame(
            [
                (1, "Python"),
                (2, "Kafka"),
                (3, "Spark"),
            ],
            ["id", "skill"]
        )

        # 3. 처리 결과를 HDFS에 저장
        output_path = f"{hdfs_uri}/verification/spark-output"

        result.write.mode("overwrite").parquet(output_path)

        # 4. HDFS 저장 결과 재조회
        saved = spark.read.parquet(output_path)

        saved.show(truncate=False)

        assert saved.count() == 3

        print("SPARK_HDFS_INTEGRATION_SUCCESS")

    finally:
        spark.stop()


if __name__ == "__main__":
    main()
