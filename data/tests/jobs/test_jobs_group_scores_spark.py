"""Run using a local Spark image; no DB/network service is required."""

import unittest

try:
    from pyspark.sql import SparkSession
except ImportError:
    SparkSession = None


@unittest.skipIf(SparkSession is None, "PySpark runtime required")
class GroupSparkScoreTests(unittest.TestCase):
    def test_spark_django_score_parity(self):
        from apps.jobs.scoring import score_posting
        from data.spark.jobs.jobs_match_daily import calculate_scores

        spark = (
            SparkSession.builder.master("local[2]")
            .appName("job-requirement-group-parity")
            .config("spark.ui.enabled", "false")
            .config("spark.sql.shuffle.partitions", "2")
            .getOrCreate()
        )
        try:
            profiles = {1: {"java": 2, "python": 2}, 2: {"kotlin": 1},
                        3: {"java": 1, "kotlin": 2}, 4: {}, 5: {"python": 1}}
            jobs = {1: [("java", True, 1), ("kotlin", True, 1), ("python", True, None)],
                    2: [("java", True, None), ("kotlin", False, None)],
                    3: [],
                    4: [("java", True, None), ("redis", False, 1), ("python", False, 1)]}
            desired = {1: {"backend"}, 2: {"backend"}, 3: set(), 4: set(), 5: {"backend"}}
            users = spark.createDataFrame([(k,) for k in profiles], "user_id long")
            postings = spark.createDataFrame([(k, ["backend"]) for k in jobs],
                                             "job_posting_id long, job_roles array<string>")
            posting_skills = spark.createDataFrame(
                [(k, *item) for k, items in jobs.items() for item in items],
                "job_posting_id long, skill_slug string, is_required boolean, alternative_group int",
            )
            user_skills = spark.createDataFrame(
                [(k, slug, level) for k, values in profiles.items() for slug, level in values.items()],
                "user_id long, skill_slug string, level int",
            )
            desired_roles = spark.createDataFrame(
                [(k, slug) for k, values in desired.items() for slug in values],
                "user_id long, role_slug string",
            )
            rows = calculate_scores(users, postings, posting_skills, user_skills, desired_roles).collect()
            self.assertEqual(len(rows), len(profiles) * len(jobs))
            for row in rows:
                expected = score_posting(jobs[row.job_posting_id], ["backend"],
                                         profiles[row.user_id], desired[row.user_id])
                self.assertEqual({key: row[key] for key in expected}, expected)
        finally:
            spark.stop()
