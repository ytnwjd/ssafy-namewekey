"""PyFlink 잡: chat.events → 방 × 10분 구간 집계 → ES wekey-chat-activity.

계산은 consumer/chat_activity.py에 있다. 여기서는 Kafka 소스 · 상태 · ES 쓰기만 잇는다.

- 처음 시작하면 토픽 처음부터, 그 뒤로는 커밋한 위치부터 읽는다.
- (방, 구간) 상태는 체크포인트에 같이 저장된다. 재시작하면 상태와 Kafka 위치가 같이 되돌아가
  같은 이벤트를 다시 읽어도 수가 늘지 않는다. ES 문서는 덮어쓰기라 다시 써도 같다.
- 지난 구간 상태는 STATE_TTL(2일) 뒤 지운다. 구간이 끝난 지 LATE_LIMIT(1일)가 지난 이벤트는
  세지 않아서, 상태가 지워진 구간을 1부터 다시 세어 ES 집계를 덮어쓰지 않는다.

실행 (data 폴더, Kafka · Flink compose가 떠 있을 때):
  docker compose -f docker-compose.yml -f docker-compose-kafka.yml -f docker-compose-flink.yml \\
    exec jobmanager /opt/flink/bin/flink run -d -py /opt/flink/usrlib/consumer/chat_activity_job.py \\
    --es-url http://host.docker.internal:9200
"""

from __future__ import annotations

import argparse
import json
import logging
import os
from typing import Any

from consumer.chat_activity import INDEX, STATE_TTL, EsWriter, apply_event, state_key, try_parse

logger = logging.getLogger(__name__)


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="채팅 활동 집계 Flink 잡")
    parser.add_argument("--bootstrap", default=os.getenv("KAFKA_BOOTSTRAP_SERVERS", "kafka:29092"))
    parser.add_argument("--topic", default=os.getenv("KAFKA_TOPIC_CHAT", "chat.events"))
    parser.add_argument("--group", default=os.getenv("KAFKA_CHAT_GROUP", "chat-activity-flink"))
    parser.add_argument(
        "--es-url", default=os.getenv("CHAT_ACTIVITY_ES_URL", "http://host.docker.internal:9200")
    )
    parser.add_argument("--index", default=INDEX)
    return parser.parse_args(argv)


def create_count_function():
    """(방, 구간)마다 센 event_id · 보낸 사람을 ValueState에 둔다."""
    from pyflink.common import Time
    from pyflink.common.typeinfo import Types
    from pyflink.datastream.functions import KeyedProcessFunction, RuntimeContext
    from pyflink.datastream.state import StateTtlConfig, ValueStateDescriptor

    class ChatActivityCount(KeyedProcessFunction):
        def open(self, runtime_context: RuntimeContext):
            descriptor = ValueStateDescriptor("chat_bucket_v1", Types.STRING())
            descriptor.enable_time_to_live(
                StateTtlConfig.new_builder(
                    Time.milliseconds(int(STATE_TTL.total_seconds() * 1000))
                ).build()
            )
            self.bucket = runtime_context.get_state(descriptor)

        def process_element(self, value: str, ctx):
            stored = self.bucket.value()
            state, doc = apply_event(json.loads(stored) if stored else None, json.loads(value))
            if doc is None:  # 이미 센 이벤트
                return
            self.bucket.update(json.dumps(state, separators=(",", ":")))
            yield json.dumps(doc, ensure_ascii=False)

    return ChatActivityCount()


def create_es_sink(es_url: str, index: str):
    """문서를 ES에 덮어쓰는 map. 열 때 인덱스를 만든다."""
    from pyflink.datastream.functions import MapFunction, RuntimeContext

    class EsSink(MapFunction):
        def open(self, runtime_context: RuntimeContext):
            self.writer = EsWriter(es_url, index)
            self.writer.ensure_index()

        def map(self, value: str) -> str:
            return self.writer.write(json.loads(value))

    return EsSink()


def build_job(args: argparse.Namespace) -> Any:
    from pyflink.common import Types, WatermarkStrategy
    from pyflink.common.serialization import SimpleStringSchema
    from pyflink.datastream import StreamExecutionEnvironment
    from pyflink.datastream.connectors.kafka import (
        KafkaOffsetResetStrategy,
        KafkaOffsetsInitializer,
        KafkaSource,
    )

    env = StreamExecutionEnvironment.get_execution_environment()
    env.enable_checkpointing(10_000)

    source = (
        KafkaSource.builder()
        .set_bootstrap_servers(args.bootstrap)
        .set_group_id(args.group)
        .set_topics(args.topic)
        .set_value_only_deserializer(SimpleStringSchema())
        .set_starting_offsets(
            KafkaOffsetsInitializer.committed_offsets(KafkaOffsetResetStrategy.EARLIEST)
        )
        .build()
    )
    events = (
        env.from_source(source, WatermarkStrategy.no_watermarks(), "chat.events source")
        .map(try_parse, output_type=Types.STRING())
        .name("parse chat event")
        .filter(lambda value: value is not None)
    )
    docs = (
        events.key_by(lambda value: state_key(json.loads(value)), key_type=Types.STRING())
        .process(create_count_function(), output_type=Types.STRING())
        .name("count per room x 10 min")
    )
    written = docs.map(create_es_sink(args.es_url, args.index), output_type=Types.STRING()).name(
        f"write {args.index}"
    )
    written.print("chat activity written")

    logger.info(
        "starting chat activity job: bootstrap=%s topic=%s group=%s es=%s index=%s",
        args.bootstrap,
        args.topic,
        args.group,
        args.es_url,
        args.index,
    )
    return env


def main(argv: list[str] | None = None) -> None:
    build_job(parse_args(argv)).execute("chat activity per room x 10 min")


if __name__ == "__main__":
    main()
