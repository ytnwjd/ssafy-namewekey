import json
import unittest
from datetime import datetime, timedelta, timezone

from common.bluesky_message import (
    BlueskyMessageError,
    jetstream_timestamp,
    to_message,
)
from consumer.bluesky_trends import (
    event_time_ms,
    post_contributions,
)
from consumer.bluesky_windows import (
    contribution_rows,
    has_safe_event_time,
)


class BlueskyEventTimeContractTests(unittest.TestCase):

    def make_message(self):
        now = datetime.now(timezone.utc)
        occurred = now - timedelta(minutes=2)

        payload = {
            "uri": "at://did:plc:regression/app.bsky.feed.post/test",
            "cid": "bafytest",
            "text": "Python",
            "created_at": (
                now + timedelta(hours=8)
            ).isoformat(),
        }

        return to_message(
            payload,
            occurred_at=occurred.isoformat(),
        )

    def test_future_created_at_does_not_control_windows(self):
        message = self.make_message()
        raw = json.dumps(message)

        self.assertTrue(has_safe_event_time(raw))

        rows = list(
            contribution_rows(raw, lambda _: ["python"])
        )

        self.assertEqual(len(rows), 3)

        expected = event_time_ms(message["occurred_at"])

        self.assertTrue(
            all(row[4] == expected for row in rows)
        )

    def test_future_envelope_timestamp_rejected(self):
        message = self.make_message()

        message["occurred_at"] = (
            datetime.now(timezone.utc)
            + timedelta(hours=8)
        ).isoformat(
            timespec="milliseconds"
        ).replace("+00:00", "Z")

        self.assertFalse(
            has_safe_event_time(json.dumps(message))
        )

    def test_replay_preserves_window_assignment(self):
        message = self.make_message()

        replay = to_message(
            message["payload"],
            occurred_at=message["occurred_at"],
        )

        self.assertEqual(
            post_contributions(
                message, lambda _: ["python"]
            ),
            post_contributions(
                replay, lambda _: ["python"]
            ),
        )

    def test_future_jetstream_cursor_rejected(self):
        future = (
            datetime.now(timezone.utc)
            + timedelta(hours=8)
        )

        with self.assertRaises(BlueskyMessageError):
            jetstream_timestamp(
                int(future.timestamp() * 1_000_000)
            )


if __name__ == "__main__":
    unittest.main()
