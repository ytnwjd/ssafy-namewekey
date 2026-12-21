import json
import unittest

from common.bluesky_message import to_message
from consumer.bluesky_job_validation import validate_raw


class JobValidationTests(unittest.TestCase):
    def test_valid_message_preserved(self):
        raw = json.dumps(to_message({
            "uri": "at://did:plc:abcdefghijklmnopqrstuvwx/app.bsky.feed.post/abc",
            "cid": "bafyfirst123",
            "text": "Kafka 공부",
            "created_at": "2026-12-21T01:30:00Z",
        }))
        self.assertEqual(validate_raw(raw), raw)

    def test_invalid_json_rejected(self):
        with self.assertRaises(ValueError):
            validate_raw("{broken")
