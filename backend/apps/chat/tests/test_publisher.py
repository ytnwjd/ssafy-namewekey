"""chat_outbox → Kafka 발행기: 보냄 표시 · 실패 재시도 · 여러 발행기 겹침 (가짜 producer)."""

import json
import uuid
from datetime import timedelta

import pytest
from django.core.management import CommandError, call_command
from django.db import connections
from django.utils import timezone

from apps.chat import publisher
from apps.chat.models import ChatOutbox
from apps.chat.publisher import LEASE, MAX_ATTEMPTS, claim, publish_batch

pytestmark = pytest.mark.django_db


class FakeProducer:
    """produce한 것을 모아 두고 flush 때 배달 결과를 알린다.

    fail: {key: 실패 이유}, silent: 답하지 않을 key 집합 (시간 초과 흉내).
    """

    def __init__(self, fail=None, silent=()):
        self.sent = []
        self.fail = fail or {}
        self.silent = set(silent)
        self._pending = []

    def produce(self, topic, key, value, headers, on_delivery):
        self.sent.append({"topic": topic, "key": key.decode(), "value": json.loads(value)})
        self._pending.append((key.decode(), on_delivery))

    def poll(self, _timeout):
        return 0

    def flush(self, _timeout):
        for key, callback in self._pending:
            if key in self.silent:
                continue
            callback(self.fail.get(key), None)
        self._pending = []
        return 0


def make_event(room_id="7", **kwargs):
    event_id = uuid.uuid4()
    kwargs.setdefault("next_attempt_at", timezone.now() - timedelta(seconds=1))
    return ChatOutbox.objects.create(
        event_id=event_id,
        topic="chat.events",
        event_type="chat.message.created",
        message_key=room_id,
        envelope={"event_id": str(event_id), "payload": {"room_id": room_id}},
        **kwargs,
    )


def test_sends_due_events_in_order_and_marks_sent():
    first, second = make_event("1"), make_event("2")
    producer = FakeProducer()

    assert publish_batch(producer) == (2, 0)

    assert [m["key"] for m in producer.sent] == ["1", "2"]
    assert producer.sent[0]["topic"] == "chat.events"
    assert producer.sent[0]["value"]["event_id"] == str(first.event_id)
    for row in ChatOutbox.objects.filter(id__in=[first.id, second.id]):
        assert row.status == ChatOutbox.Status.SENT
        assert row.sent_at is not None
        assert row.attempt_count == 1
        assert row.lock_token is None and row.locked_until is None


def test_skips_sent_and_not_yet_due_events():
    make_event(status=ChatOutbox.Status.SENT)
    make_event(next_attempt_at=timezone.now() + timedelta(minutes=5))
    producer = FakeProducer()

    assert publish_batch(producer) == (0, 0)
    assert producer.sent == []


def test_failed_delivery_backs_off_and_keeps_pending():
    ok, bad = make_event("1"), make_event("2")
    before = timezone.now()

    assert publish_batch(FakeProducer(fail={"2": "broker down"})) == (1, 1)

    bad.refresh_from_db()
    assert bad.status == ChatOutbox.Status.PENDING
    assert bad.attempt_count == 1
    assert bad.last_error == "broker down"
    assert bad.next_attempt_at > before + timedelta(seconds=1)
    assert bad.lock_token is None
    ok.refresh_from_db()
    assert ok.status == ChatOutbox.Status.SENT
    # 기다리는 동안에는 다시 보내지 않는다
    assert publish_batch(FakeProducer()) == (0, 0)


def test_no_answer_within_flush_counts_as_failure():
    row = make_event("1")

    assert publish_batch(FakeProducer(silent={"1"})) == (0, 1)

    row.refresh_from_db()
    assert row.status == ChatOutbox.Status.PENDING
    assert "시간 초과" in row.last_error


def test_gives_up_after_max_attempts():
    row = make_event("1", attempt_count=MAX_ATTEMPTS - 1)

    publish_batch(FakeProducer(fail={"1": "broker down"}))

    row.refresh_from_db()
    assert row.status == ChatOutbox.Status.FAILED
    assert row.attempt_count == MAX_ATTEMPTS


def test_backoff_grows_and_caps():
    assert publisher.backoff(1) == timedelta(seconds=2)
    assert publisher.backoff(3) == timedelta(seconds=8)
    assert publisher.backoff(30) == timedelta(seconds=publisher.MAX_BACKOFF_SECONDS)


# ── 여러 발행기 ──


def test_claimed_rows_are_not_claimed_again_until_lease_expires():
    row = make_event("1")
    now = timezone.now()

    assert [r.id for r in claim(uuid.uuid4(), now=now)] == [row.id]
    # 다른 발행기: 빌린 시간 안에는 못 가져간다
    assert claim(uuid.uuid4(), now=now + LEASE - timedelta(seconds=1)) == []
    # 앞 발행기가 죽어 빌린 시간이 지나면 다시 가져간다
    assert [r.id for r in claim(uuid.uuid4(), now=now + LEASE)] == [row.id]


def test_late_result_does_not_overwrite_row_taken_by_another_publisher():
    row = make_event("1")
    now = timezone.now()
    first_token = uuid.uuid4()
    rows = claim(first_token, now=now)
    # 첫 발행기가 오래 멈춘 사이 두 번째가 가져가 보냈다
    second_token = uuid.uuid4()
    claim(second_token, now=now + LEASE)
    publisher._finish(rows, {row.id: "늦은 실패"}, first_token, now + LEASE)

    row.refresh_from_db()
    assert row.lock_token == second_token
    assert row.attempt_count == 0
    assert row.last_error == ""


@pytest.mark.django_db(transaction=True, serialized_rollback=True)
def test_row_locked_by_another_transaction_is_skipped():
    locked, free = make_event("1"), make_event("2")
    other = connections.create_connection("default")
    try:
        other.set_autocommit(False)
        with other.cursor() as cursor:
            cursor.execute("SELECT id FROM chat_outbox WHERE id = %s FOR UPDATE", [locked.id])
        assert [r.id for r in claim(uuid.uuid4())] == [free.id]
    finally:
        other.rollback()
        other.close()


def test_command_requires_bootstrap_servers(settings):
    settings.KAFKA_BOOTSTRAP_SERVERS = ""
    with pytest.raises(CommandError):
        call_command("publish_chat_events", "--once")


def test_command_once_drains_outbox(settings, monkeypatch, capsys):
    settings.KAFKA_BOOTSTRAP_SERVERS = "kafka.test:9092"
    producer = FakeProducer()
    topics = []
    command = "apps.chat.management.commands.publish_chat_events"
    monkeypatch.setattr(f"{command}.make_producer", lambda servers: producer)
    monkeypatch.setattr(f"{command}.ensure_topics", lambda servers, names: topics.extend(names))
    for room in ("1", "2", "3"):
        make_event(room)

    call_command("publish_chat_events", "--once", "--batch", "2")

    assert topics == ["chat.events"]
    assert len(producer.sent) == 3
    assert "끝: 보냄 3건, 실패 0건" in capsys.readouterr().out
    assert not ChatOutbox.objects.exclude(status=ChatOutbox.Status.SENT).exists()
