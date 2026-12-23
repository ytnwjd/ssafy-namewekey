"""Bluesky 사전 추출 기술 기반 윈도우 집계 테스트."""

import json
import unittest
from unittest.mock import Mock

from common.bluesky_message import to_message
from consumer.bluesky_skills import extract_post_skills
from consumer.bluesky_trends import event_time_ms
from consumer.bluesky_windows import (
    contribution_rows,
    enriched_contribution_rows,
)


class BlueskyEnrichedWindowTests(unittest.TestCase):

    @staticmethod
    def make_raw():
        return json.dumps(to_message({
            "uri": (
                "at://did:plc:abcdefghijklmnopqrstuvwx/"
                "app.bsky.feed.post/window001"
            ),
            "cid": "bafyfirst123",
            "text": "Kafka, Flink, Kafka",
            "created_at": "2026-12-21T01:30:45Z",
        }, occurred_at="2026-12-21T01:30:45Z"))

    def test_all_skill_window_pairs_preserved(self):
        rows = list(enriched_contribution_rows(
            (self.make_raw(), ["101", "102"])
        ))

        self.assertEqual(len(rows), 6)

        self.assertEqual(
            {(row[0], row[1]) for row in rows},
            {
                (skill_id, size)
                for skill_id in ("101", "102")
                for size in ("1m", "1h", "24h")
            },
        )

        self.assertTrue(
            all(row[3] == 1 for row in rows)
        )

    def test_duplicate_skill_ids_count_once(self):
        rows = list(enriched_contribution_rows(
            (self.make_raw(), ["101", "101"])
        ))

        self.assertEqual(len(rows), 3)
        self.assertEqual(
            {row[1] for row in rows},
            {"1m", "1h", "24h"},
        )

    def test_no_skill_ids_produce_no_rows(self):
        self.assertEqual(
            list(enriched_contribution_rows(
                (self.make_raw(), [])
            )),
            [],
        )

    def test_extraction_called_only_once(self):
        raw = self.make_raw()
        extract = Mock(return_value=["101", "102"])

        post = extract_post_skills(raw, extract)
        rows = list(enriched_contribution_rows(post))

        self.assertEqual(len(rows), 6)
        extract.assert_called_once_with(
            "Kafka, Flink, Kafka"
        )

    def test_original_contribution_contract_preserved(self):
        raw = self.make_raw()

        expected = list(contribution_rows(
            raw,
            lambda _: ["101", "102"],
        ))

        actual = list(enriched_contribution_rows(
            (raw, ["101", "102"])
        ))

        self.assertEqual(actual, expected)

    def test_event_timestamp_preserved(self):
        rows = list(enriched_contribution_rows(
            (self.make_raw(), ["101"])
        ))

        expected = event_time_ms(
            "2026-12-21T01:30:45Z"
        )

        self.assertTrue(
            all(row[4] == expected for row in rows)
        )

    def test_window_start_boundaries(self):
        rows = list(enriched_contribution_rows(
            (self.make_raw(), ["101"])
        ))

        expected = {
            "1m": event_time_ms(
                "2026-12-21T01:30:00Z"
            ),
            "1h": event_time_ms(
                "2026-12-21T01:00:00Z"
            ),
            "24h": event_time_ms(
                "2026-12-21T00:00:00Z"
            ),
        }

        self.assertEqual(
            {row[1]: row[2] for row in rows},
            expected,
        )

    def test_preextracted_ids_are_authoritative(self):
        rows = list(enriched_contribution_rows(
            (self.make_raw(), ["999"])
        ))

        self.assertEqual(len(rows), 3)
        self.assertEqual(
            {row[0] for row in rows},
            {"999"},
        )


if __name__ == "__main__":
    unittest.main()
