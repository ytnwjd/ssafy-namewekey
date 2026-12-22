import unittest

from data.spark.jobs.jobs_load_counts import parse_load_counts


class LoadCountsTests(unittest.TestCase):
    def setUp(self):
        self.counts = {
            "INSERTED_JOBS": 991,
            "SKIPPED_JOBS": 12,
            "EXISTING_JOBS": 0,
            "UPDATED_JOB_ROLES": 0,
            "INSERTED_SKILL_RELATIONS": 2272,
            "EXPECTED_SKILL_RELATIONS": 2272,
        }

    def parse(self):
        return parse_load_counts(
            "\n".join(f"{k}: {v}" for k, v in self.counts.items()), 1003
        )

    def test_initial(self):
        self.assertEqual(self.parse(), self.counts)

    def test_replay(self):
        self.counts.update(
            INSERTED_JOBS=0,
            EXISTING_JOBS=991,
            INSERTED_SKILL_RELATIONS=0,
            UPDATED_JOB_ROLES=1,
        )
        self.assertEqual(self.parse(), self.counts)

    def test_invalid(self):
        for key, value in [
            ("INSERTED_JOBS", 990),
            ("SKIPPED_JOBS", -1),
            ("EXISTING_JOBS", "bad"),
            ("UPDATED_JOB_ROLES", 1),
            ("INSERTED_SKILL_RELATIONS", 2271),
        ]:
            with self.subTest(key=key):
                old = self.counts[key]
                self.counts[key] = value
                with self.assertRaises(RuntimeError):
                    self.parse()
                self.counts[key] = old

    def test_missing(self):
        del self.counts["EXISTING_JOBS"]
        with self.assertRaises(RuntimeError):
            self.parse()

    def test_duplicate(self):
        stdout = "\n".join(f"{k}: {v}" for k, v in self.counts.items())
        with self.assertRaises(RuntimeError):
            parse_load_counts(stdout + "\nINSERTED_JOBS: 991", 1003)
