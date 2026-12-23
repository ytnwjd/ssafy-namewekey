"""Bluesky Kafka 발행 및 delivery ACK 확인."""

import asyncio
import os
import random
import time
import logging

from collector.bluesky_jetstream import convert_event
from common.bluesky_message import (
    BlueskyMessageError,
    jetstream_timestamp,
    serialize,
    to_message,
)


DEFAULT_TOPIC = "bluesky.raw"
# Backward-compatible test/import name; runtime code uses the configured topic.
TOPIC = DEFAULT_TOPIC
MAX_RETRIES = 3
logger = logging.getLogger(__name__)


class DeliveryError(RuntimeError):
    pass


def producer_config(bootstrap_servers: str) -> dict:
    return {
        "bootstrap.servers": bootstrap_servers,
        "client.id": "bluesky-collector-producer-01",
        "acks": "all",
        "enable.idempotence": True,
        "partitioner": "murmur2_random",
        "max.in.flight.requests.per.connection": 5,
        "delivery.timeout.ms": 30_000,
        "request.timeout.ms": 10_000,
        "linger.ms": 0,
        "compression.type": "lz4",
    }


class BlueskyProducer:
    def __init__(self, producer, *, topic=DEFAULT_TOPIC, sleep=time.sleep):
        self.producer = producer
        self.topic = topic
        self.sleep = sleep

    def publish(self, message: dict) -> None:
        # 재시도에서도 같은 Key와 Envelope를 사용한다.
        key, value = serialize(message)

        for attempt in range(MAX_RETRIES + 1):
            result = []

            def on_delivery(error, record):
                result.append(error)

            self.producer.produce(
                self.topic,
                key=key,
                value=value,
                on_delivery=on_delivery,
            )

            deadline = time.monotonic() + 35

            while not result:
                if time.monotonic() >= deadline:
                    raise DeliveryError("delivery outcome unknown")

                self.producer.poll(0.1)

            error = result[0]

            if error is None:
                return

            if not error.retriable() or attempt == MAX_RETRIES:
                raise DeliveryError("Kafka delivery failed") from None

            self.sleep(random.uniform(0, min(2 ** attempt, 30)))

    async def handle_event(self, event: dict) -> None:
        try:
            payload = convert_event(event)

            if payload is None:
                return

            message = to_message(
                payload,
                occurred_at=jetstream_timestamp(
                    event.get("time_us")
                ),
            )
        except BlueskyMessageError as exc:
            # A malformed upstream event must not poison the reconnect loop.
            # Returning lets run_stream persist its timestamp cursor without
            # publishing data that violates the Kafka contract.
            logger.warning("Skipping invalid Jetstream post: %s", exc)
            return

        # ACK 대기 중 asyncio 이벤트 루프를 차단하지 않는다.
        await asyncio.to_thread(self.publish, message)


def create_producer(
    bootstrap_servers: str,
    topic: str | None = None,
) -> BlueskyProducer:
    from confluent_kafka import Producer

    return BlueskyProducer(
        Producer(producer_config(bootstrap_servers)),
        topic=topic or os.getenv("KAFKA_TOPIC_BLUESKY", DEFAULT_TOPIC),
    )
