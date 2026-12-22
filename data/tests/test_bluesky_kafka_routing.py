import json
import unittest

from common.bluesky_message import to_message
from consumer.bluesky_kafka_routing import route_record


class RoutingTests(unittest.TestCase):
    def test_invalid_utf8(self):
        route, key, value = route_record((None, b"\xff", 1, 42))
        self.assertEqual(route, "dlq")
        self.assertEqual(key, "bluesky.raw:1:42")
        self.assertEqual(json.loads(value)["error"]["error_code"], "invalid_utf8")

    def test_invalid_json(self):
        route, _, value = route_record((None, b"{broken", 0, 7))
        self.assertEqual(route, "dlq")
        self.assertIsNone(json.loads(value)["original_message"])

    def test_invalid_schema(self):
        route, _, value = route_record((None, b"{}", 0, 8))
        self.assertEqual(route, "dlq")
        self.assertEqual(
            json.loads(value)["error"]["error_code"],
            "schema_validation_failed",
        )

    def test_valid_record_and_key_mismatch(self):
        uri = "at://did:plc:abcdefghijklmnopqrstuvwx/app.bsky.feed.post/post001"
        raw = json.dumps(to_message({
            "uri": uri,
            "cid": "bafyfirst123",
            "text": "Kafka 공부",
            "created_at": "2026-12-21T01:30:00Z",
        })).encode()

        self.assertEqual(route_record((uri.encode(), raw, 0, 1))[0], "valid")

        other = uri.replace("post001", "post002").encode()
        route, _, value = route_record((other, raw, 0, 2))
        self.assertEqual(route, "dlq")
        self.assertEqual(
            json.loads(value)["error"]["error_code"],
            "key_payload_mismatch",
        )
