import unittest

from common.bluesky_message import (
    BlueskyMessageError,
    serialize,
    to_message,
)
from collector.bluesky_jetstream import convert_event


def sample_event():
    return {
        "did": "did:plc:abcdefghijklmnopqrstuvwx",
        "kind": "commit",
        "time_us": 1797814800000000,
        "commit": {
            "operation": "create",
            "collection": "app.bsky.feed.post",
            "rkey": "3lxyzabc12345",
            "cid": "bafyreihdwdcefgh4dqkjv67uzcmw7ojee6xedzdetojuzjevtenxquvyku",
            "record": {
                "$type": "app.bsky.feed.post",
                "text": "Kafka와 Flink를 공부합니다.",
                "createdAt": "2026-12-21T10:00:00+09:00",
                "langs": ["ko"],
                "tags": ["Kafka", "Flink"],
            },
        },
    }


class JetstreamTests(unittest.TestCase):

    def test_create_post(self):
        payload = convert_event(sample_event())

        self.assertEqual(
            payload["uri"],
            "at://did:plc:abcdefghijklmnopqrstuvwx/"
            "app.bsky.feed.post/3lxyzabc12345",
        )
        self.assertEqual(
            payload["created_at"],
            "2026-12-21T01:00:00.000Z",
        )
        self.assertEqual(payload["tags"], ["Kafka", "Flink"])

    def test_ignore_non_commit(self):
        self.assertIsNone(convert_event({"kind": "identity"}))

    def test_ignore_update_and_delete(self):
        for operation in ("update", "delete"):
            with self.subTest(operation=operation):
                event = sample_event()
                event["commit"]["operation"] = operation
                self.assertIsNone(convert_event(event))

    def test_ignore_repost(self):
        event = sample_event()
        event["commit"]["collection"] = "app.bsky.feed.repost"
        self.assertIsNone(convert_event(event))

    def test_ignore_blank_text(self):
        event = sample_event()
        event["commit"]["record"]["text"] = " "
        self.assertIsNone(convert_event(event))

    def test_missing_cid(self):
        event = sample_event()
        del event["commit"]["cid"]

        with self.assertRaises(BlueskyMessageError):
            convert_event(event)

    def test_normalize_tags(self):
        event = sample_event()
        event["commit"]["record"]["tags"] = [
            "#Kafka", "Kafka", "Flink", "bad tag",
        ]

        self.assertEqual(
            convert_event(event)["tags"],
            ["Kafka", "Flink"],
        )

    def test_reply(self):
        event = sample_event()
        parent = (
            "at://did:plc:abcdefghijklmnopqrstuvwx/"
            "app.bsky.feed.post/parent123"
        )

        event["commit"]["record"]["reply"] = {
            "parent": {"uri": parent, "cid": "bafytest"},
        }

        self.assertEqual(
            convert_event(event)["reply_parent_uri"],
            parent,
        )

    def test_quote(self):
        event = sample_event()
        quoted = (
            "at://did:plc:abcdefghijklmnopqrstuvwx/"
            "app.bsky.feed.post/quoted123"
        )

        event["commit"]["record"]["embed"] = {
            "$type": "app.bsky.embed.record",
            "record": {"uri": quoted, "cid": "bafytest"},
        }

        self.assertEqual(
            convert_event(event)["quoted_post_uri"],
            quoted,
        )

    def test_record_with_media_quote(self):
        event = sample_event()
        quoted = (
            "at://did:plc:abcdefghijklmnopqrstuvwx/"
            "app.bsky.feed.post/quoted123"
        )

        event["commit"]["record"]["embed"] = {
            "$type": "app.bsky.embed.recordWithMedia",
            "record": {
                "$type": "app.bsky.embed.record",
                "record": {"uri": quoted, "cid": "bafytest"},
            },
        }

        self.assertEqual(
            convert_event(event)["quoted_post_uri"],
            quoted,
        )

    def test_message_integration(self):
        payload = convert_event(sample_event())
        message = to_message(payload)
        key, value = serialize(message)

        self.assertEqual(key.decode(), payload["uri"])
        self.assertTrue(value)


if __name__ == "__main__":
    unittest.main()
