"""Kafka 전송 클라이언트 (confluent-kafka).

- 브로커 주소·토픽은 .env (KAFKA_BOOTSTRAP_SERVERS, KAFKA_TOPIC_NEWS)
- 시작할 때 토픽이 있는지 먼저 확인한다. 브로커가 토픽을 자동 생성하지 않으므로
  오타 토픽이면 전송 timeout까지 기다리지 않고 바로 알린다
- 재시도: 일시적인 네트워크·브로커 오류는 librdkafka가 delivery.timeout.ms 안에서 자동 재시도한다.
  멱등 프로듀서(enable.idempotence)라 재시도해도 같은 메시지가 두 번 쌓이지 않는다
- 전송 결과는 delivery 콜백으로 받아 성공·실패 건수와 실패 사유를 모은다
"""

import logging
from dataclasses import dataclass, field

from confluent_kafka import KafkaException, Producer

logger = logging.getLogger(__name__)

DELIVERY_TIMEOUT_MS = 30_000


class KafkaUnavailableError(RuntimeError):
    """브로커에 연결할 수 없거나 토픽이 없을 때."""


@dataclass
class DeliveryStats:
    sent: int = 0  # produce()로 큐에 넣은 건수
    delivered: int = 0  # 브로커가 받았다고 확인한 건수
    failed: int = 0  # 재시도 후에도 실패했거나 flush 시간 안에 확인되지 않은 건수
    errors: list[str] = field(default_factory=list)

    def snapshot(self) -> "DeliveryStats":
        return DeliveryStats(self.sent, self.delivered, self.failed, list(self.errors))

    def since(self, before: "DeliveryStats") -> "DeliveryStats":
        return DeliveryStats(
            self.sent - before.sent,
            self.delivered - before.delivered,
            self.failed - before.failed,
            self.errors[len(before.errors) :],
        )


def producer_config(bootstrap_servers: str) -> dict:
    return {
        "bootstrap.servers": bootstrap_servers,
        "client.id": "news-producer",
        "acks": "all",
        "enable.idempotence": True,
        "delivery.timeout.ms": DELIVERY_TIMEOUT_MS,
        "linger.ms": 20,
        "compression.type": "gzip",
    }


class NewsProducer:
    def __init__(self, bootstrap_servers: str, topic: str, producer: Producer | None = None) -> None:
        self.bootstrap_servers = bootstrap_servers
        self.topic = topic
        self._producer = producer or Producer(producer_config(bootstrap_servers))
        self.stats = DeliveryStats()

    def ensure_topic(self, timeout: float = 10.0) -> None:
        """브로커 연결과 토픽 존재를 확인한다. 문제가 있으면 KafkaUnavailableError."""
        try:
            metadata = self._producer.list_topics(topic=self.topic, timeout=timeout)
        except KafkaException as exc:
            raise KafkaUnavailableError(
                f"cannot reach Kafka at {self.bootstrap_servers}: {exc}"
            ) from exc
        topic_meta = metadata.topics.get(self.topic)
        if topic_meta is None or topic_meta.error is not None:
            raise KafkaUnavailableError(
                f"topic {self.topic!r} not found on {self.bootstrap_servers} "
                "(run: docker compose -f docker-compose-kafka.yml run --rm kafka-init)"
            )

    def send(self, key: bytes, value: bytes) -> None:
        """비동기 전송. 결과는 delivery 콜백에서 stats에 반영된다."""
        try:
            self._produce(key, value)
        except BufferError:
            # 내부 전송 큐가 가득 참 → 쌓인 결과를 처리해 자리를 만든 뒤 한 번 더
            self._producer.poll(1.0)
            try:
                self._produce(key, value)
            except BufferError as exc:
                self._record_failure(key, f"local queue full: {exc}")
                return
        except KafkaException as exc:
            self._record_failure(key, str(exc))
            return
        self.stats.sent += 1
        self._producer.poll(0)  # 이미 끝난 전송의 콜백 처리

    def flush(self, timeout: float = DELIVERY_TIMEOUT_MS / 1000 + 5) -> int:
        """남은 메시지 전송을 기다린다. 시간 안에 확인되지 않은 건수는 실패로 센다."""
        remaining = self._producer.flush(timeout)
        if remaining:
            self.stats.failed += remaining
            self.stats.errors.append(f"{remaining} message(s) not confirmed within {timeout:.0f}s")
            logger.error("%d message(s) not confirmed within %.0fs", remaining, timeout)
        return remaining

    def _produce(self, key: bytes, value: bytes) -> None:
        self._producer.produce(self.topic, key=key, value=value, on_delivery=self._on_delivery)

    def _on_delivery(self, err, msg) -> None:
        if err is None:
            self.stats.delivered += 1
            return
        key = msg.key() if msg is not None else None
        self._record_failure(key, str(err))

    def _record_failure(self, key: bytes | None, reason: str) -> None:
        self.stats.failed += 1
        self.stats.errors.append(f"{key.decode() if key else None}: {reason}")
        logger.error("delivery failed: key=%s reason=%s", key, reason)
