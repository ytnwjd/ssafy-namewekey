import unittest
from unittest.mock import patch

from common.bluesky_message import to_message
from producer.bluesky_producer import (
    BlueskyProducer,
    DeliveryError,
    TOPIC,
)


def sample_message():
    return to_message({
        "uri": (
            "at://did:plc:abcdefghijklmnopqrstuvwx/"
            "app.bsky.feed.post/3lxyzabc12345"
        ),
        "cid": "bafyreihdwdcefgh4dqkjv67uzcmw7ojee6xedzdetojuzjevtenxquvyku",
        "text": "Kafka와 Flink를 공부합니다.",
        "created_at": "2026-12-21T01:00:00Z",
    })


class FakeError:
    def __init__(self, retryable):
        self.retryable = retryable

    def retriable(self):
        return self.retryable


class FakeProducer:
    def __init__(self, errors):
        self.errors = iter(errors)
        self.calls = []
        self.callback = None

    def produce(self, topic, *, key, value, on_delivery):
        self.calls.append((topic, key, value))
        self.callback = on_delivery

    def poll(self, timeout):
        self.callback(next(self.errors), None)


class BlueskyProducerTests(unittest.TestCase):
    def test_invalid_jetstream_post_is_skipped_without_publish(self):
        fake = FakeProducer([])
        producer = BlueskyProducer(fake)

        with patch(
            "producer.bluesky_producer.convert_event",
            return_value={"uri": "not-a-did-post"},
        ):
            import asyncio

            asyncio.run(producer.handle_event({"event": "malformed"}))

        self.assertEqual(fake.calls, [])

    def test_configured_topic_is_used(self):
        fake = FakeProducer([None])
        BlueskyProducer(fake, topic="bluesky.raw.v2").publish(sample_message())

        self.assertEqual(fake.calls[0][0], "bluesky.raw.v2")

    def test_ack_success(self):
        fake = FakeProducer([None])
        BlueskyProducer(fake).publish(sample_message())

        self.assertEqual(len(fake.calls), 1)
        self.assertEqual(fake.calls[0][0], TOPIC)
        self.assertTrue(fake.calls[0][1].startswith(b"at://did:"))

    def test_retry_preserves_key_and_value(self):
        fake = FakeProducer([FakeError(True), None])

        BlueskyProducer(fake, sleep=lambda _: None).publish(
            sample_message()
        )

        self.assertEqual(len(fake.calls), 2)
        self.assertEqual(fake.calls[0], fake.calls[1])

    def test_permanent_failure(self):
        fake = FakeProducer([FakeError(False)])

        with self.assertRaises(DeliveryError):
            BlueskyProducer(fake).publish(sample_message())

        self.assertEqual(len(fake.calls), 1)

    def test_retry_limit(self):
        fake = FakeProducer([FakeError(True)] * 4)

        with self.assertRaises(DeliveryError):
            BlueskyProducer(fake, sleep=lambda _: None).publish(
                sample_message()
            )

        self.assertEqual(len(fake.calls), 4)


if __name__ == "__main__":
    unittest.main()
