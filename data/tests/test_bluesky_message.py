import json
import unittest

from common.bluesky_message import (
    BlueskyMessageError,
    serialize,
    to_message,
    utc_milliseconds,
    validate_message,
)


def sample_payload():
    return {
        "uri": (
            "at://did:plc:abcdefghijklmnopqrstuvwx/"
            "app.bsky.feed.post/3lxyzabc12345"
        ),
        "cid": "bafyreihdwdcefgh4dqkjv67uzcmw7ojee6xedzdetojuzjevtenxquvyku",
        "text": "Kafka와 Flink를 공부합니다.",
        "created_at": "2026-12-21T01:00:00Z",
    }


class BlueskyMessageTests(unittest.TestCase):
    def test_valid_message_and_key(self):
        message = to_message(sample_payload())
        key, value = serialize(message)

        self.assertEqual(key.decode(), sample_payload()["uri"])
        self.assertEqual(json.loads(value), message)
        self.assertEqual(message["event_type"], "bluesky.post.collected")
        self.assertEqual(
            message["payload"]["created_at"],
            "2026-12-21T01:00:00.000Z",
        )

    def test_missing_required_field(self):
        payload = sample_payload()
        del payload["cid"]
        with self.assertRaises(BlueskyMessageError):
            to_message(payload)

    def test_blank_text_rejected(self):
        payload = sample_payload()
        payload["text"] = "   "
        with self.assertRaises(BlueskyMessageError):
            to_message(payload)

    def test_handle_uri_rejected(self):
        payload = sample_payload()
        payload["uri"] = "at://example.com/app.bsky.feed.post/abc"
        with self.assertRaises(BlueskyMessageError):
            to_message(payload)

    def test_duplicate_tags_rejected(self):
        payload = sample_payload()
        payload["tags"] = ["Kafka", "Kafka"]
        with self.assertRaises(BlueskyMessageError):
            to_message(payload)

    def test_hash_tag_rejected(self):
        payload = sample_payload()
        payload["tags"] = ["#Kafka"]
        with self.assertRaises(BlueskyMessageError):
            to_message(payload)

    def test_timezone_conversion(self):
        self.assertEqual(
            utc_milliseconds("2026-12-21T10:00:00+09:00"),
            "2026-12-21T01:00:00.000Z",
        )

    def test_naive_timestamp_rejected(self):
        with self.assertRaises(BlueskyMessageError):
            utc_milliseconds("2026-12-21T10:00:00")

    def test_invalid_version_rejected(self):
        message = to_message(sample_payload())
        message["schema_version"] = 2
        with self.assertRaises(BlueskyMessageError):
            validate_message(message)

    def test_unknown_payload_field_rejected(self):
        payload = sample_payload()
        payload["unexpected"] = "value"
        with self.assertRaises(BlueskyMessageError):
            to_message(payload)

    def test_retry_preserves_envelope(self):
        message = to_message(sample_payload())
        self.assertEqual(serialize(message), serialize(message))


if __name__ == "__main__":
    unittest.main()
