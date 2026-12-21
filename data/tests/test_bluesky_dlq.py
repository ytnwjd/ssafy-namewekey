import unittest
from uuid import UUID

from consumer.bluesky_dlq import build_dlq


class BlueskyDLQTests(unittest.TestCase):
    def test_metadata_only(self):
        key, record = build_dlq(1, 42, None, "invalid_json")

        self.assertEqual(key, b"bluesky.raw:1:42")
        self.assertEqual(UUID(record["dlq_id"]).version, 4)
        self.assertEqual(record["source"], "flink-bluesky-trends")
        self.assertIsNone(record["original_message"])
        self.assertFalse(record["recovery"]["is_replayable"])
        self.assertEqual(record["error"]["stage"], "deserialize")

    def test_safe_uri_key(self):
        uri = (
            "at://did:plc:abcdefghijklmnopqrstuvwx/"
            "app.bsky.feed.post/post001"
        )
        key, record = build_dlq(0, 10, uri, "schema_validation_failed")
        self.assertEqual(key.decode(), uri)
        self.assertEqual(record["original"]["key"], uri)

    def test_unsafe_key_masked(self):
        key, record = build_dlq(2, 5, b"\xff", "invalid_utf8")
        self.assertEqual(key, b"bluesky.raw:2:5")
        self.assertIsNone(record["original"]["key"])

    def test_invalid_metadata_rejected(self):
        with self.assertRaises(ValueError):
            build_dlq(-1, 0, None, "invalid_json")

        with self.assertRaises(ValueError):
            build_dlq(0, 1, None, "elasticsearch_unavailable")
