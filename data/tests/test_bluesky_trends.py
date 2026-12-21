import unittest

from common.bluesky_message import to_message
from consumer.bluesky_trends import (
    event_time_ms,
    post_contributions,
    window_start,
)


def sample_message():
    return to_message({
        "uri": (
            "at://did:plc:abcdefghijklmnopqrstuvwx/"
            "app.bsky.feed.post/3lxyzabc12345"
        ),
        "cid": "bafyreihdwdcefgh4dqkjv67uzcmw7ojee6xedzdetojuzjevtenxquvyku",
        "text": "Kafka와 Flink, Kafka를 공부합니다.",
        "created_at": "2026-12-21T01:30:00.000Z",
        "search_keywords": ["Python"],
    })


class BlueskyTrendTests(unittest.TestCase):

    def test_time_conversion(self):
        self.assertEqual(
            event_time_ms("1970-01-01T00:00:01.000Z"),
            1000,
        )

    def test_hour_boundary(self):
        self.assertEqual(window_start(3_599_999, 3_600_000), 0)
        self.assertEqual(
            window_start(3_600_000, 3_600_000),
            3_600_000,
        )

    def test_day_boundary(self):
        self.assertEqual(
            window_start(86_400_000, 86_400_000),
            86_400_000,
        )

    def test_invalid_window_size(self):
        with self.assertRaises(ValueError):
            window_start(1000, 0)

    def test_duplicate_skills_count_once(self):
        rows = post_contributions(
            sample_message(),
            lambda text: ["kafka", "flink", "kafka"],
        )

        self.assertEqual(len(rows), 6)
        self.assertTrue(all(row["count"] == 1 for row in rows))

        self.assertEqual(
            {row["skill_id"] for row in rows},
            {"kafka", "flink"},
        )

    def test_only_post_text_is_extracted(self):
        captured = []

        def extract(text):
            captured.append(text)
            return ["kafka"]

        rows = post_contributions(sample_message(), extract)

        self.assertEqual(
            captured,
            ["Kafka와 Flink, Kafka를 공부합니다."],
        )
        self.assertEqual(len(rows), 3)
        self.assertNotIn("python", {r["skill_id"] for r in rows})

    def test_no_skills(self):
        self.assertEqual(
            post_contributions(sample_message(), lambda _: []),
            [],
        )

    def test_window_sizes(self):
        rows = post_contributions(
            sample_message(),
            lambda _: ["kafka"],
        )

        self.assertEqual(
            {row["window_size"] for row in rows},
            {"1m", "1h", "24h"},
        )


if __name__ == "__main__":
    unittest.main()
