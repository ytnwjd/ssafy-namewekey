import unittest

from common.extract_skills import extract_skills
from consumer.bluesky_skills import make_skill_id_extractor
from consumer.bluesky_trends import post_contributions
from common.bluesky_message import to_message


class BlueskySkillTests(unittest.TestCase):
    def test_real_dictionary(self):
        self.assertEqual(
            extract_skills("Kafka, Flink, Kafka"),
            ["kafka", "flink"],
        )

    def test_id_mapping(self):
        # 테스트용 ID
        extract = make_skill_id_extractor({
            "kafka": "101",
            "flink": "102",
        })

        self.assertEqual(
            extract("Kafka, Flink, Kafka"),
            ["101", "102"],
        )

    def test_missing_id_rejected(self):
        extract = make_skill_id_extractor({"kafka": "101"})

        with self.assertRaisesRegex(ValueError, "flink"):
            extract("Kafka, Flink")

    def test_real_extraction_to_windows(self):
        message = to_message({
            "uri": (
                "at://did:plc:abcdefghijklmnopqrstuvwx/"
                "app.bsky.feed.post/3lxyzabc12345"
            ),
            "cid": "bafyreihdwdcefgh4dqkjv67uzcmw7ojee6xedzdetojuzjevtenxquvyku",
            "text": "Kafka와 Flink를 공부합니다. Kafka",
            "created_at": "2026-12-21T01:30:00Z",
            "search_keywords": ["Python"],
        })

        extract = make_skill_id_extractor({
            "kafka": "101",
            "flink": "102",
        })

        rows = post_contributions(message, extract)

        self.assertEqual(len(rows), 4)
        self.assertEqual(
            {row["skill_id"] for row in rows},
            {"101", "102"},
        )
        self.assertEqual(
            {row["window_size"] for row in rows},
            {"1h", "24h"},
        )


if __name__ == "__main__":
    unittest.main()
