import unittest

from common.bluesky_message import to_message
from consumer.bluesky_dedup import (
    DedupAction,
    SeenPost,
    classify_post,
)


def sample_message():
    return to_message({
        "uri": (
            "at://did:plc:abcdefghijklmnopqrstuvwx/"
            "app.bsky.feed.post/3lxyzabc12345"
        ),
        "cid": "bafyfirst123",
        "text": "Kafka와 Flink를 공부합니다.",
        "created_at": "2026-12-21T01:30:00Z",
    })


class BlueskyDedupTests(unittest.TestCase):
    def test_first_observation(self):
        message = sample_message()

        action, state = classify_post(message, None)

        self.assertEqual(action, DedupAction.NEW)
        self.assertEqual(state.uri, message["payload"]["uri"])
        self.assertEqual(state.first_cid, "bafyfirst123")

    def test_same_uri_and_cid(self):
        message = sample_message()
        _, state = classify_post(message, None)

        action, next_state = classify_post(message, state)

        self.assertEqual(action, DedupAction.DUPLICATE)
        self.assertEqual(next_state, state)

    def test_changed_cid_not_counted(self):
        message = sample_message()
        _, state = classify_post(message, None)

        message["payload"]["cid"] = "bafyupdated123"
        action, next_state = classify_post(message, state)

        self.assertEqual(action, DedupAction.CID_CHANGED)
        self.assertEqual(next_state.first_cid, "bafyfirst123")

    def test_different_uri_state_rejected(self):
        message = sample_message()

        wrong_state = SeenPost(
            uri=(
                "at://did:plc:abcdefghijklmnopqrstuvwx/"
                "app.bsky.feed.post/other123"
            ),
            first_cid="bafyfirst123",
        )

        with self.assertRaisesRegex(ValueError, "State URI mismatch"):
            classify_post(message, wrong_state)

    def test_retry_without_saved_state(self):
        message = sample_message()

        action, _ = classify_post(message, None)
        self.assertEqual(action, DedupAction.NEW)

        # 후속 처리 실패로 상태를 저장하지 않은 경우
        retry_action, _ = classify_post(message, None)
        self.assertEqual(retry_action, DedupAction.NEW)


if __name__ == "__main__":
    unittest.main()
