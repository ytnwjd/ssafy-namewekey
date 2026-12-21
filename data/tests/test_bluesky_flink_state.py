"""Bluesky Flink State 연산자 단위 테스트."""

import json
import unittest
from unittest.mock import Mock

from common.bluesky_message import to_message

try:
    import pyflink
except ModuleNotFoundError as exc:
    if exc.name != "pyflink":
        raise
    PYFLINK_AVAILABLE = False
else:
    PYFLINK_AVAILABLE = True

if PYFLINK_AVAILABLE:
    from consumer.bluesky_flink_state import (
        STATE_TTL_DAYS,
        BlueskyDeduplicate,
        post_uri_key,
    )


@unittest.skipUnless(
    PYFLINK_AVAILABLE,
    "PyFlink runtime is not installed",
)
class BlueskyFlinkStateTests(unittest.TestCase):

    @staticmethod
    def make_post(
        cid="bafyfirst123",
        skill_ids=None,
        post_id="state001",
    ):
        message = to_message({
            "uri": (
                "at://did:plc:abcdefghijklmnopqrstuvwx/"
                f"app.bsky.feed.post/{post_id}"
            ),
            "cid": cid,
            "text": "Kafka, Flink",
            "created_at": "2026-12-21T01:30:00Z",
        })

        if skill_ids is None:
            skill_ids = ["101", "102"]

        return json.dumps(message), skill_ids

    @staticmethod
    def make_operator(previous_cid=None):
        operator = BlueskyDeduplicate()
        operator.first_cid = Mock()
        operator.first_cid.value.return_value = previous_cid
        return operator

    def test_state_ttl_is_two_days(self):
        self.assertEqual(STATE_TTL_DAYS, 2)

    def test_uri_key_from_enriched_post(self):
        post = self.make_post()

        self.assertEqual(
            post_uri_key(post),
            json.loads(post[0])["payload"]["uri"],
        )

    def test_no_skills_does_not_access_state(self):
        operator = self.make_operator()
        post = self.make_post(skill_ids=[])

        result = list(
            operator.process_element(post, None)
        )

        self.assertEqual(result, [])
        operator.first_cid.value.assert_not_called()
        operator.first_cid.update.assert_not_called()

    def test_first_post_preserves_all_skill_ids(self):
        operator = self.make_operator()
        post = self.make_post()

        result = list(
            operator.process_element(post, None)
        )

        self.assertEqual(result, [post])
        self.assertEqual(result[0][1], ["101", "102"])

        operator.first_cid.update.assert_called_once_with(
            "bafyfirst123"
        )

    def test_duplicate_post_not_emitted(self):
        operator = self.make_operator(
            previous_cid="bafyfirst123"
        )

        post = self.make_post()

        self.assertEqual(
            list(operator.process_element(post, None)),
            [],
        )

        operator.first_cid.update.assert_not_called()

    def test_changed_cid_not_emitted(self):
        operator = self.make_operator(
            previous_cid="bafyfirst123"
        )

        post = self.make_post(
            cid="bafysecond456"
        )

        self.assertEqual(
            list(operator.process_element(post, None)),
            [],
        )

        operator.first_cid.update.assert_not_called()

    def test_missing_state_accepts_post(self):
        operator = self.make_operator(
            previous_cid=None
        )

        post = self.make_post(
            cid="bafysecond456"
        )

        self.assertEqual(
            list(operator.process_element(post, None)),
            [post],
        )

        operator.first_cid.update.assert_called_once_with(
            "bafysecond456"
        )

    def test_different_posts_have_different_keys(self):
        first = self.make_post(post_id="state001")
        second = self.make_post(post_id="state002")

        self.assertNotEqual(
            post_uri_key(first),
            post_uri_key(second),
        )


if __name__ == "__main__":
    unittest.main()
