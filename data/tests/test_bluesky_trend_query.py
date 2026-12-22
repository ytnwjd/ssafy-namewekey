import unittest
from datetime import datetime, timezone
from unittest.mock import patch

from consumer.bluesky_trend_query import hour_bounds, rising_trends


class TrendQueryTests(unittest.TestCase):
    def test_hour_bounds(self):
        start, end = hour_bounds(
            datetime(2026, 12, 21, 4, 35, tzinfo=timezone.utc)
        )
        self.assertEqual(start.hour, 3)
        self.assertEqual(end.hour, 4)
        self.assertEqual(end.minute, 0)

    @patch("consumer.bluesky_trend_query.fetch_counts")
    def test_rising(self, fetch):
        fetch.side_effect = [
            {"101": 20, "102": 3},
            {"101": 10, "102": 5},
        ]
        rows = rising_trends(
            "http://localhost:9200",
            datetime(2026, 12, 21, 4, 35, tzinfo=timezone.utc),
        )
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["skill_id"], "101")
        self.assertEqual(rows[0]["growth_rate"], 100.0)
        self.assertEqual(fetch.call_count, 2)


if __name__ == "__main__":
    unittest.main()
