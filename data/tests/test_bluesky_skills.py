import unittest
from unittest.mock import patch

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

    def test_missing_id_skipped(self):
        extract = make_skill_id_extractor({"kafka": "101"})

        with self.assertLogs(
            "consumer.bluesky_skills", level="WARNING"
        ) as logs:
            result = extract("Kafka, Flink")

        self.assertEqual(result, ["101"])
        self.assertEqual(len(logs.output), 1)
        self.assertIn("flink", logs.output[0])

    def test_all_missing_ids_skipped(self):
        extract = make_skill_id_extractor({})

        with self.assertLogs(
            "consumer.bluesky_skills", level="WARNING"
        ) as logs:
            result = extract("Kafka, Flink")

        self.assertEqual(result, [])
        self.assertEqual(len(logs.output), 1)
        self.assertIn("kafka", logs.output[0])
        self.assertIn("flink", logs.output[0])

    def test_no_skills_without_warning(self):
        extract = make_skill_id_extractor({"kafka": "101"})

        with patch(
            "consumer.bluesky_skills.logger.warning"
        ) as warning:
            with patch(
                "consumer.bluesky_skills.extract_skills",
                return_value=[],
            ):
                self.assertEqual(extract(""), [])

        warning.assert_not_called()

    def test_extraction_continues_after_missing_id(self):
        extract = make_skill_id_extractor({"kafka": "101"})

        with self.assertLogs(
            "consumer.bluesky_skills", level="WARNING"
        ):
            self.assertEqual(extract("Flink"), [])

        self.assertEqual(extract("Kafka"), ["101"])

    def test_partial_mapping_to_windows(self):
        message = to_message({
            "uri": (
                "at://did:plc:abcdefghijklmnopqrstuvwx/"
                "app.bsky.feed.post/3lxyzabc12345"
            ),
            "cid": "bafyreihdwdcefgh4dqkjv67uzcmw7ojee6xedzdetojuzjevtenxquvyku",
            "text": "Kafka, Flink, Kafka",
            "created_at": "2026-12-21T01:30:00Z",
            "search_keywords": ["Python"],
        })

        extract = make_skill_id_extractor({"kafka": "101"})

        with self.assertLogs(
            "consumer.bluesky_skills", level="WARNING"
        ):
            rows = post_contributions(message, extract)

        self.assertEqual(len(rows), 3)
        self.assertEqual(
            {row["skill_id"] for row in rows},
            {"101"},
        )
        self.assertEqual(
            {row["window_size"] for row in rows},
            {"1m", "1h", "24h"},
        )
        self.assertTrue(
            all(row["count"] == 1 for row in rows)
        )

    def test_duplicate_mapped_ids_count_once(self):
        extract = make_skill_id_extractor({
            "kafka": "101",
            "flink": "101",
        })

        self.assertEqual(
            extract("Kafka, Flink, Kafka"),
            ["101"],
        )

    def test_extractor_error_propagates(self):
        extract = make_skill_id_extractor({"kafka": "101"})

        with patch(
            "consumer.bluesky_skills.extract_skills",
            side_effect=RuntimeError("extractor failure"),
        ):
            with self.assertRaisesRegex(
                RuntimeError, "extractor failure"
            ):
                extract("Kafka")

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

        self.assertEqual(len(rows), 6)
        self.assertEqual(
            {row["skill_id"] for row in rows},
            {"101", "102"},
        )
        self.assertEqual(
            {row["window_size"] for row in rows},
            {"1m", "1h", "24h"},
        )


class BlueskySkillFilterTests(unittest.TestCase):

    @staticmethod
    def make_raw(text):
        import json
        from common.bluesky_message import to_message

        return json.dumps(to_message({
            "uri": (
                "at://did:plc:abcdefghijklmnopqrstuvwx/"
                "app.bsky.feed.post/filter001"
            ),
            "cid": "bafyfirst123",
            "text": text,
            "created_at": "2026-12-21T01:30:00Z",
        }))

    def test_no_skills_filtered(self):
        from consumer.bluesky_skills import (
            extract_post_skills,
            has_mapped_skills,
        )

        raw = self.make_raw("오늘 날씨가 좋습니다.")
        post = extract_post_skills(raw, lambda text: [])

        self.assertEqual(post, (raw, []))
        self.assertFalse(has_mapped_skills(post))

    def test_all_unmapped_skills_filtered(self):
        from consumer.bluesky_skills import (
            extract_post_skills,
            has_mapped_skills,
        )

        raw = self.make_raw("Kafka와 Flink를 공부합니다.")
        extract = make_skill_id_extractor({})

        with self.assertLogs(
            "consumer.bluesky_skills",
            level="WARNING",
        ):
            post = extract_post_skills(raw, extract)

        self.assertEqual(post, (raw, []))
        self.assertFalse(has_mapped_skills(post))

    def test_partially_mapped_skills_pass(self):
        from consumer.bluesky_skills import (
            extract_post_skills,
            has_mapped_skills,
        )

        raw = self.make_raw("Kafka와 Flink를 공부합니다.")
        extract = make_skill_id_extractor({"kafka": "101"})

        with self.assertLogs(
            "consumer.bluesky_skills",
            level="WARNING",
        ):
            post = extract_post_skills(raw, extract)

        self.assertEqual(post, (raw, ["101"]))
        self.assertTrue(has_mapped_skills(post))

    def test_extract_called_once(self):
        from unittest.mock import Mock
        from consumer.bluesky_skills import (
            extract_post_skills,
            has_mapped_skills,
        )

        raw = self.make_raw("Kafka 공부")
        extract = Mock(return_value=["101"])

        post = extract_post_skills(raw, extract)

        self.assertTrue(has_mapped_skills(post))
        extract.assert_called_once_with("Kafka 공부")

    def test_raw_message_preserved(self):
        from consumer.bluesky_skills import extract_post_skills

        raw = self.make_raw("Kafka 공부")
        post = extract_post_skills(raw, lambda text: ["101"])

        self.assertEqual(post[0], raw)

    def test_duplicate_skill_ids_removed(self):
        from consumer.bluesky_skills import extract_post_skills

        raw = self.make_raw("Kafka Kafka Flink")
        post = extract_post_skills(
            raw,
            lambda text: ["101", "102", "101"],
        )

        self.assertEqual(post[1], ["101", "102"])

    def test_multiple_mapped_skills_preserved(self):
        from consumer.bluesky_skills import (
            extract_post_skills,
            has_mapped_skills,
        )

        raw = self.make_raw("Kafka와 Flink를 공부합니다.")
        extract = make_skill_id_extractor({
            "kafka": "101",
            "flink": "102",
        })

        post = extract_post_skills(raw, extract)

        self.assertEqual(post, (raw, ["101", "102"]))
        self.assertTrue(has_mapped_skills(post))

    def test_unexpected_extraction_error_propagates(self):
        from unittest.mock import Mock
        from consumer.bluesky_skills import extract_post_skills

        raw = self.make_raw("Kafka 공부")
        extract = Mock(side_effect=RuntimeError("extract failed"))

        with self.assertRaisesRegex(RuntimeError, "extract failed"):
            extract_post_skills(raw, extract)


if __name__ == "__main__":
    unittest.main()
