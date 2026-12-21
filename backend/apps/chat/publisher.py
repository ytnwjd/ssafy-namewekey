"""chat_outbox → Kafka 발행기.

메시지와 같은 트랜잭션에 쌓인 이벤트를 꺼내 Kafka로 보내고 보낸 것으로 표시한다.

동시성 · 전달 보장
- 꺼낼 때 select_for_update(skip_locked)로 행을 잡고, locked_until(잠깐 빌림)과 lock_token을 적는다.
  발행기를 여러 개 띄워도 같은 이벤트를 동시에 나눠 갖지 않는다.
- 결과를 적을 때는 내 lock_token인 행만 바꾼다. 빌린 시간이 지나 다른 발행기가 다시 잡은 행은
  덮어쓰지 않는다.
- 보낸 뒤 표시하기 전에 죽으면 다음 발행기가 다시 보낸다 (최소 한 번 전달).
  받는 쪽(Flink)은 event_id로 중복을 거른다.
- key는 방 id라 같은 방 이벤트는 같은 파티션으로 간다. 실패해서 다시 보낸 이벤트는 뒤에 보낸
  이벤트보다 늦게 도착할 수 있다 (집계는 순서와 상관없다).
"""

import json
import logging
import uuid
from datetime import timedelta

from django.db import transaction
from django.db.models import F, Q
from django.utils import timezone

from apps.chat.models import ChatOutbox

logger = logging.getLogger(__name__)

BATCH_SIZE = 100
# 잡아 둔 행을 다른 발행기가 가져가지 못하는 시간 (보내는 시간보다 넉넉하게)
LEASE = timedelta(seconds=60)
# Kafka가 이 시간 안에 받았다고 답하지 않으면 실패로 보고 다시 보낸다
FLUSH_TIMEOUT = 15
MAX_ATTEMPTS = 10
MAX_BACKOFF_SECONDS = 300


def backoff(attempt_count):
    """다음에 보낼 때까지 기다릴 시간: 2, 4, 8 ... 초, 최대 5분."""
    return timedelta(seconds=min(2**attempt_count, MAX_BACKOFF_SECONDS))


def claim(token, now=None, batch_size=BATCH_SIZE):
    """보낼 차례인 이벤트를 잡아 돌려준다 (id 순서)."""
    now = now or timezone.now()
    with transaction.atomic():
        ids = list(
            ChatOutbox.objects.select_for_update(skip_locked=True)
            .filter(status=ChatOutbox.Status.PENDING, next_attempt_at__lte=now)
            .filter(Q(locked_until__isnull=True) | Q(locked_until__lte=now))
            .order_by("id")
            .values_list("id", flat=True)[:batch_size]
        )
        ChatOutbox.objects.filter(id__in=ids).update(locked_until=now + LEASE, lock_token=token)
    return list(ChatOutbox.objects.filter(id__in=ids, lock_token=token).order_by("id"))


def _send(producer, rows):
    """rows를 보내고 {id: 실패 이유 또는 None}을 돌려준다. 답이 없으면 결과에 없다."""
    results = {}

    def on_delivery(row_id):
        def callback(err, _msg):
            results[row_id] = str(err) if err else None

        return callback

    for row in rows:
        try:
            producer.produce(
                row.topic,
                key=row.message_key.encode(),
                value=json.dumps(row.envelope, ensure_ascii=False).encode(),
                headers={"event_type": row.event_type},
                on_delivery=on_delivery(row.id),
            )
        except Exception as exc:  # 큐가 가득 찼거나 설정 오류: 이 행만 실패로 둔다
            results[row.id] = str(exc)
        producer.poll(0)
    producer.flush(FLUSH_TIMEOUT)
    return results


def _finish(rows, results, token, now):
    sent = [row.id for row in rows if row.id in results and results[row.id] is None]
    mine = ChatOutbox.objects.filter(lock_token=token)
    if sent:
        mine.filter(id__in=sent).update(
            status=ChatOutbox.Status.SENT,
            sent_at=now,
            attempt_count=F("attempt_count") + 1,
            locked_until=None,
            lock_token=None,
            last_error="",
        )
    failed = [row for row in rows if row.id not in sent]
    for row in failed:
        error = results.get(row.id) or "Kafka 응답 없음 (시간 초과)"
        attempts = row.attempt_count + 1
        mine.filter(id=row.id).update(
            status=ChatOutbox.Status.FAILED if attempts >= MAX_ATTEMPTS else row.status,
            attempt_count=attempts,
            next_attempt_at=now + backoff(attempts),
            last_error=error[:500],
            locked_until=None,
            lock_token=None,
        )
        logger.warning("chat event %s 발행 실패 (%d번째): %s", row.event_id, attempts, error)
    return len(sent), len(failed)


def publish_batch(producer, batch_size=BATCH_SIZE):
    """한 묶음을 보낸다. (보냄, 실패) 수를 돌려준다."""
    token = uuid.uuid4()
    rows = claim(token, batch_size=batch_size)
    if not rows:
        return 0, 0
    results = _send(producer, rows)
    return _finish(rows, results, token, timezone.now())


def make_producer(bootstrap_servers):
    """idempotent producer: Kafka 안에서 재전송으로 생기는 중복 · 순서 꼬임을 막는다."""
    from confluent_kafka import Producer

    return Producer(
        {
            "bootstrap.servers": bootstrap_servers,
            "client.id": "wekey-chat-publisher",
            "enable.idempotence": True,
            "acks": "all",
            "linger.ms": 5,
            "message.timeout.ms": FLUSH_TIMEOUT * 1000 - 1000,
        }
    )


def ensure_topics(bootstrap_servers, topics, partitions=1, replication=1):
    """토픽이 없으면 만든다 (브로커가 자동 생성을 막아 두었다)."""
    from confluent_kafka.admin import AdminClient, NewTopic

    admin = AdminClient({"bootstrap.servers": bootstrap_servers})
    existing = set(admin.list_topics(timeout=10).topics)
    missing = [
        NewTopic(t, num_partitions=partitions, replication_factor=replication) for t in topics
    ]
    missing = [t for t in missing if t.topic not in existing]
    for topic, future in admin.create_topics(missing).items() if missing else []:
        try:
            future.result()
            logger.info("Kafka 토픽 %s 만듦", topic)
        except Exception as exc:  # 다른 발행기가 먼저 만든 경우 등
            logger.info("Kafka 토픽 %s 만들기 건너뜀: %s", topic, exc)
