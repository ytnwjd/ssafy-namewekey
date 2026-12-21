import unittest

from consumer.bluesky_ranking import rank_rising


class BlueskyRankingTests(unittest.TestCase):

    def test_rising_order(self):
        rows = rank_rising(
            {"kafka": 30, "flink": 20},
            {"kafka": 10, "flink": 15},
        )
        self.assertEqual(rows[0]["skill_id"], "kafka")
        self.assertEqual(rows[0]["change_count"], 20)
        self.assertEqual(rows[0]["growth_rate"], 200.0)
        self.assertEqual(rows[0]["rank"], 1)

    def test_new_keyword(self):
        row = rank_rising({"python": 3}, {})[0]
        self.assertTrue(row["is_new"])
        self.assertIsNone(row["growth_rate"])

    def test_unchanged_and_falling_excluded(self):
        self.assertEqual(
            rank_rising(
                {"kafka": 5, "flink": 2},
                {"kafka": 5, "flink": 4},
            ),
            [],
        )

    def test_limit_and_tie(self):
        rows = rank_rising(
            {"b": 5, "a": 5, "c": 2},
            {},
            limit=1,
        )
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["skill_id"], "a")

    def test_invalid_count(self):
        with self.assertRaises(ValueError):
            rank_rising({"kafka": -1}, {})


if __name__ == "__main__":
    unittest.main()
