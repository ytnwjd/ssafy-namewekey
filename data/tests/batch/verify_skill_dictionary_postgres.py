"""실제 스킬 사전을 테스트 전용 Spark와 PostgreSQL에서 검증한다."""

import os
import unittest
from pathlib import Path

from pyspark.sql import SparkSession

from news_daily import aggregate, load_categories, load_skills, read_articles, read_company_terms
from news_daily_db import connect, input_counts, lock_date, save, window

CONFIG = Path("/opt/wekey/config")
JDBC_JAR = Path("/opt/airflow/jdbc/postgresql.jar")
DAY = "2026-11-26"
EMPTY_DAY = "2026-11-27"
FIXTURE_DATABASE = "skill_dictionary_fixture"


def stored(day):
    with connect() as conn:
        rows = conn.execute(
            """SELECT company_id, article_count, category_counts, top_keywords, top_skills
               FROM news_stat_daily WHERE stat_date = %s ORDER BY company_id NULLS FIRST""",
            (day,),
        ).fetchall()
    return {
        company: dict(article_count=count, category_counts=categories, top_keywords=keywords,
                      top_skills=skills)
        for company, count, categories, keywords, skills in rows
    }


class FullDictionaryIntegration(unittest.TestCase):
    def assert_fixture(self):
        expected = {
            "POSTGRES_HOST": "postgres-dictionary",
            "POSTGRES_PORT": "5432",
            "POSTGRES_DB": FIXTURE_DATABASE,
            "POSTGRES_USER": FIXTURE_DATABASE,
            "REPORT_COMMENTARY": "off",
            "GMS_API_KEY": "",
        }
        self.assertEqual({key: os.environ.get(key) for key in expected}, expected)
        with connect() as conn:
            self.assertEqual(
                conn.execute("SELECT current_database(), current_user, id FROM skill_dictionary_fixture_marker")
                .fetchall(),
                [(FIXTURE_DATABASE, FIXTURE_DATABASE, 12)],
            )

    def test_full_dictionary_with_postgres(self):
        self.assert_fixture()
        dictionary = CONFIG / "skills.yaml"
        self.assertTrue(os.statvfs(dictionary).f_flag & os.ST_RDONLY)
        skills = load_skills(dictionary)
        self.assertEqual(len(skills), 130)
        categories = load_categories(CONFIG / "categories.yaml")
        self.assertTrue(JDBC_JAR.is_file(), f"Missing JDBC driver: {JDBC_JAR}")

        spark = (
            SparkSession.builder.master("local[2]").appName("WeKey full skill dictionary fixture")
            .config("spark.jars", str(JDBC_JAR))
            .config("spark.ui.enabled", "false")
            .config("spark.driver.host", "127.0.0.1")
            .config("spark.driver.bindAddress", "127.0.0.1")
            .config("spark.sql.shuffle.partitions", "2")
            .getOrCreate()
        )
        self.addCleanup(spark.stop)
        spark.sparkContext.setLogLevel("WARN")

        def run_day(day, expected_counts):
            with connect() as conn:
                lock_date(conn, day)
                counts = input_counts(day)
                self.assertEqual(counts, expected_counts)
                results = aggregate(
                    read_articles(spark, window(day)), skills, categories, read_company_terms(spark),
                )
                save(conn, day, results, counts, categories)
            self.assertEqual(stored(day), results)
            return results

        results = run_day(DAY, (6, 6, 5))
        self.assertEqual({company: row["article_count"] for company, row in results.items()},
                         {None: 6, 11: 1, 22: 2, 33: 1, 44: 1, 55: 1})
        for row in results.values():
            expected_categories = dict.fromkeys(categories, 0)
            expected_categories["신사업·기술"] = row["article_count"]
            self.assertEqual(row["category_counts"], expected_categories)
            self.assertEqual(row["top_keywords"], [])

        rankings = {
            # Company rows expose matches that fall below the global cutoff.
            11: ("cpp", "csharp", "dotnet", "java", "python"),
            33: ("docker", "docker-compose"),
            44: ("react", "react-native"),
            55: ("flink", "hadoop", "kotlin", "linux", "pinia", "redux"),
        }
        for company, slugs in rankings.items():
            with self.subTest(company=company):
                self.assertEqual(results[company]["top_skills"], [dict(slug=slug, count=1) for slug in slugs])

        # 영문 별칭 기사와 조사 결합 한글 별칭 기사에서 각각 한 번 집계된다.
        self.assertEqual(results[22]["top_skills"], [
            dict(slug="python", count=2),
            dict(slug="javascript", count=1),
        ])
        self.assertEqual(results[None]["top_skills"], [
            dict(slug="python", count=3),
            *(dict(slug=slug, count=1) for slug in
              ("cpp", "csharp", "docker", "docker-compose", "dotnet", "flink", "hadoop", "java", "javascript")),
        ])

        empty = run_day(EMPTY_DAY, (0, 0, 0))
        self.assertEqual(empty, {None: dict(article_count=0, category_counts=dict.fromkeys(categories, 0),
                                           top_keywords=[], top_skills=[])})
        self.assertEqual(stored(DAY), results)

        # The production save may replace physical rows; their logical contents must stay identical.
        self.assertEqual(run_day(DAY, (6, 6, 5)), results)
        self.assertEqual(stored(EMPTY_DAY), empty)


if __name__ == "__main__":
    unittest.main(verbosity=2)
