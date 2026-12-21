"""Bluesky URI별 Flink Keyed State 중복 제거."""

import json

from pyflink.common import Types
from pyflink.common.time import Time
from pyflink.datastream.functions import KeyedProcessFunction
from pyflink.datastream.state import (
    StateTtlConfig,
    ValueStateDescriptor,
)

from consumer.bluesky_dedup import (
    DedupAction,
    SeenPost,
    classify_post,
)


STATE_TTL_DAYS = 2


def post_uri_key(post) -> str:
    """검증된 메시지의 URI를 Flink Key로 사용한다."""
    message = json.loads(post[0])
    return message["payload"]["uri"]


class BlueskyDeduplicate(KeyedProcessFunction):

    def open(self, runtime_context):
        descriptor = ValueStateDescriptor(
            "bluesky-first-cid",
            Types.STRING(),
        )

        ttl_config = (
            StateTtlConfig.new_builder(
                Time.days(STATE_TTL_DAYS)
            )
            .update_ttl_on_create_and_write()
            .never_return_expired()
            .build()
        )

        descriptor.enable_time_to_live(ttl_config)
        self.first_cid = runtime_context.get_state(descriptor)

    def process_element(self, value, ctx):
        raw, skill_ids = value

        if not skill_ids:
            return

        message = json.loads(raw)
        uri = message["payload"]["uri"]

        previous_cid = self.first_cid.value()

        previous = (
            SeenPost(uri=uri, first_cid=previous_cid)
            if previous_cid is not None
            else None
        )

        action, next_state = classify_post(message, previous)

        if action == DedupAction.NEW:
            self.first_cid.update(next_state.first_cid)
            yield value

        # 동일 URI 및 CID 변경은 추가 집계하지 않는다.


def attach_dedup(stream):
    """기술 ID가 포함된 게시글 스트림에 URI 중복 제거를 연결한다."""
    return (
        stream
        .key_by(post_uri_key, key_type=Types.STRING())
        .process(
            BlueskyDeduplicate(),
            output_type=Types.TUPLE([
                Types.STRING(),
                Types.LIST(Types.STRING()),
            ]),
        )
    )
