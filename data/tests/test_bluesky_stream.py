import json
import unittest
from urllib.parse import parse_qs, urlparse

from collector.bluesky_stream import (
    build_stream_url,
    decode_event,
)


class BlueskyStreamTests(unittest.TestCase):

    def test_subscription_collection(self):
        url = build_stream_url()
        params = parse_qs(urlparse(url).query)

        self.assertEqual(
            params["wantedCollections"],
            ["app.bsky.feed.post"],
        )
        self.assertNotIn("cursor", params)

    def test_cursor_in_url(self):
        url = build_stream_url(cursor=123456)
        params = parse_qs(urlparse(url).query)

        self.assertEqual(params["cursor"], ["123456"])

    def test_negative_cursor_rejected(self):
        with self.assertRaises(ValueError):
            build_stream_url(cursor=-1)

    def test_boolean_cursor_rejected(self):
        with self.assertRaises(ValueError):
            build_stream_url(cursor=True)

    def test_decode_json(self):
        raw = json.dumps({"kind": "commit", "time_us": 123})
        self.assertEqual(decode_event(raw)["kind"], "commit")

    def test_invalid_json_rejected(self):
        with self.assertRaises(json.JSONDecodeError):
            decode_event("{broken")

    def test_non_object_rejected(self):
        with self.assertRaises(ValueError):
            decode_event("[]")


if __name__ == "__main__":
    unittest.main()
