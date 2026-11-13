"""PyFlink entry point for parsing, URL change detection, enrichment, and PostgreSQL persistence."""

import json
import logging
import os
from typing import Any

from common import message
from consumer.flink_state import create_url_state_function, url_key
from consumer.sink import create_postgres_persistence_map

logger = logging.getLogger(__name__)


def route_message(raw: str | bytes, source_topic: str) -> tuple[str, str]:
    """Return (valid, original JSON) or (dlq, serialized common DLQ JSON)."""
    try:
        parsed = message.parse_message(raw)
    except message.MessageError as exc:
        dlq_record = message.dlq_message(raw, exc, source_topic=source_topic)
        serialized = json.dumps(dlq_record, ensure_ascii=False, separators=(",", ":"))
        logger.warning("message routed to DLQ: type=%s reason=%s", dlq_record["error_type"], exc)
        return "dlq", serialized

    logger.info(
        "valid article: article_id=%s url=%s", parsed["article_id"], parsed["url"]
    )
    # Keep the Producer's original JSON as the downstream stream value.
    return "valid", raw.decode("utf-8") if isinstance(raw, bytes) else raw


class ParseAndRoute:
    """Picklable PyFlink map callable; its pure routing logic is locally testable."""

    def __init__(self, source_topic: str) -> None:
        self.source_topic = source_topic

    def __call__(self, raw: str) -> tuple[str, str]:
        return route_message(raw, self.source_topic)


def build_job() -> Any:
    # Import PyFlink lazily so route_message remains usable without a local Flink install.
    from pyflink.common import Types, WatermarkStrategy
    from pyflink.common.serialization import SimpleStringSchema
    from pyflink.datastream import StreamExecutionEnvironment
    from pyflink.datastream.connectors.kafka import (
        DeliveryGuarantee,
        KafkaOffsetsInitializer,
        KafkaRecordSerializationSchema,
        KafkaSink,
        KafkaSource,
    )

    bootstrap_servers = os.getenv("KAFKA_BOOTSTRAP_SERVERS", "kafka:29092")
    source_topic = os.getenv("KAFKA_TOPIC_NEWS", "news.raw")
    dlq_topic = os.getenv("KAFKA_TOPIC_DLQ", "news.dlq")
    group_id = os.getenv("KAFKA_CONSUMER_GROUP", "news-flink-b02")

    env = StreamExecutionEnvironment.get_execution_environment()
    env.enable_checkpointing(10_000)

    kafka_source = (
        KafkaSource.builder()
        .set_bootstrap_servers(bootstrap_servers)
        .set_group_id(group_id)
        .set_topics(source_topic)
        .set_value_only_deserializer(SimpleStringSchema())
        .set_starting_offsets(KafkaOffsetsInitializer.latest())
        .build()
    )
    routed = (
        env.from_source(kafka_source, WatermarkStrategy.no_watermarks(), "news.raw source")
        .map(ParseAndRoute(source_topic), output_type=Types.TUPLE([Types.STRING(), Types.STRING()]))
        .name("parse and validate news JSON")
    )

    dlq_stream = routed.filter(lambda item: item[0] == "dlq").map(
        lambda item: item[1], output_type=Types.STRING()
    )
    dlq_sink = (
        KafkaSink.builder()
        .set_bootstrap_servers(bootstrap_servers)
        .set_record_serializer(
            KafkaRecordSerializationSchema.builder()
            .set_topic(dlq_topic)
            .set_value_serialization_schema(SimpleStringSchema())
            .build()
        )
        .set_delivery_guarantee(DeliveryGuarantee.AT_LEAST_ONCE)
        .build()
    )
    dlq_stream.sink_to(dlq_sink).name("write news.dlq")

    valid_stream = routed.filter(lambda item: item[0] == "valid").map(
        lambda item: item[1], output_type=Types.STRING()
    )
    # Parse again here to convert the raw B-02 JSON stream into validated fields
    # for key selection and the B-03 enrichment operator.
    parsed_stream = valid_stream.map(
        lambda raw: json.dumps(message.parse_message(raw), ensure_ascii=False),
        output_type=Types.STRING(),
    )
    keyed_articles = parsed_stream.key_by(
        lambda raw: url_key(json.loads(raw)), key_type=Types.STRING()
    )
    processed_stream = keyed_articles.process(
        create_url_state_function(), output_type=Types.STRING()
    )
    save_stream = processed_stream.filter(lambda raw: json.loads(raw)["save_required"])
    persisted_stream = save_stream.map(
        create_postgres_persistence_map(), output_type=Types.STRING()
    ).name("PostgreSQL transactional persistence")
    persisted_stream.print("PostgreSQL persisted article").name("PostgreSQL persistence acknowledgement log")
    processed_stream.print("article processing result (B-04)").name("processing audit log")

    logger.info(
        "starting Flink consumer: bootstrap=%s input=%s dlq=%s group=%s",
        bootstrap_servers,
        source_topic,
        dlq_topic,
        group_id,
    )
    return env


def main() -> None:
    env = build_job()
    env.execute("news raw parser and DLQ router")


if __name__ == "__main__":
    main()
