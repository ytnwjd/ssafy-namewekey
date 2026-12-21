"""Kafka 메타데이터를 보존하며 Bluesky 메시지를 분기한다."""

import json

from common.bluesky_message import validate_message
from consumer.bluesky_dlq import build_dlq, safe_key


def route_record(row):
    key, value, partition, offset = row
    key = bytes(key) if key is not None else None

    def failed(code):
        dlq_key, record = build_dlq(partition, offset, key, code)
        return "dlq", dlq_key.decode("utf-8"), json.dumps(record)

    try:
        raw = bytes(value).decode("utf-8") if value is not None else ""
    except UnicodeDecodeError:
        return failed("invalid_utf8")

    try:
        message = json.loads(raw)
    except json.JSONDecodeError:
        return failed("invalid_json")

    try:
        validate_message(message)
    except (ValueError, TypeError, KeyError):
        return failed("schema_validation_failed")

    decoded_key = safe_key(key)

    if decoded_key is None:
        return failed("invalid_message_key")

    if decoded_key != message["payload"]["uri"]:
        return failed("key_payload_mismatch")

    return "valid", decoded_key, raw


class PublishDLQ:
    """브로커 ACK 확인 후에만 처리 성공을 반환한다."""

    def __init__(self, bootstrap_servers):
        self.bootstrap_servers = bootstrap_servers
        self.producer = None

    def __call__(self, row):
        if self.producer is None:
            from confluent_kafka import Producer

            self.producer = Producer({
                "bootstrap.servers": self.bootstrap_servers,
                "client.id": "flink-bluesky-producer-01",
                "acks": "all",
                "enable.idempotence": True,
                "delivery.timeout.ms": 10000,
            })

        result = []

        def delivered(error, message):
            result.append(error)

        _, key, value = row

        self.producer.produce(
            "bluesky.dlq",
            key=key.encode("utf-8"),
            value=value.encode("utf-8"),
            on_delivery=delivered,
        )

        pending = self.producer.flush(15)

        if pending or not result or result[0] is not None:
            raise RuntimeError("Bluesky DLQ delivery failed")

        return "bluesky.dlq acknowledged"


def attach_routing(env, bootstrap_servers):
    from pyflink.common import Types
    from pyflink.table import StreamTableEnvironment

    table_env = StreamTableEnvironment.create(env)
    servers = bootstrap_servers.replace("'", "''")

    table_env.execute_sql(f"""
        CREATE TEMPORARY TABLE bluesky_input (
            record_key BYTES,
            record_value BYTES,
            k_partition INT METADATA FROM 'partition' VIRTUAL,
            k_offset BIGINT METADATA FROM 'offset' VIRTUAL
        ) WITH (
            'connector' = 'kafka',
            'topic' = 'bluesky.raw',
            'properties.bootstrap.servers' = '{servers}',
            'properties.group.id' = 'flink-bluesky-trends',
            'properties.auto.offset.reset' = 'earliest',
            'scan.startup.mode' = 'group-offsets',
            'key.format' = 'raw',
            'key.fields' = 'record_key',
            'value.format' = 'raw',
            'value.fields-include' = 'EXCEPT_KEY'
        )
    """)

    table = table_env.from_path("bluesky_input")
    raw = table_env.to_data_stream(table)

    routed = raw.map(
        route_record,
        output_type=Types.TUPLE([
            Types.STRING(), Types.STRING(), Types.STRING()
        ]),
    )

    valid = routed.filter(
        lambda row: row[0] == "valid"
    ).map(
        lambda row: row[2],
        output_type=Types.STRING(),
    )

    dlq = routed.filter(lambda row: row[0] == "dlq")

    dlq.map(
        PublishDLQ(bootstrap_servers),
        output_type=Types.STRING(),
    ).name("bluesky-dlq-publish").print("bluesky-dlq-ack")

    return valid
