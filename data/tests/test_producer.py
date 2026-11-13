"""producer 테스트. Kafka 브로커 없이 confluent_kafka.Producer를 가짜로 바꿔 확인한다."""

import json
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest
from confluent_kafka import KafkaError, KafkaException

from common import message
from common.models import Article, CollectStats
from common.runtime import StopController
from producer import main as producer_main
from producer.kafka_client import KafkaUnavailableError, NewsProducer, producer_config
from producer.serializer import serialize
from scripts import send_test_messages

TOPIC = "news.raw"


def _article(path: str = "1", **overrides) -> Article:
    now = datetime(2026, 11, 13, 2, 0, 3, tzinfo=timezone.utc)
    fields = dict(
        url=f"https://example.com/news/{path}",
        source="naver_news",
        title=f"네이버 뉴스 {path}",
        summary="요약",
        publisher=None,
        published_at=now,
        collected_at=now,
        companies=["네이버"],
    )
    fields.update(overrides)
    return Article(**fields)


def _stats(source: str, **overrides) -> CollectStats:
    now = datetime.now(timezone.utc)
    fields = dict(source=source, started_at=now, finished_at=now, fetched=1, valid=1, skipped=0)
    fields.update(overrides)
    return CollectStats(**fields)


class FakeMessage:
    def __init__(self, key):
        self._key = key

    def key(self):
        return self._key


class FakeProducer:
    """produce()를 기록하고, flush()/poll() 때 delivery 콜백을 호출한다.

    fail_keys에 있는 key는 전송 실패로, full_times만큼 produce()에서 BufferError를 낸다.
    """

    def __init__(self, topics=(TOPIC,), fail_keys=(), full_times=0, undelivered=0):
        self.topics = set(topics)
        self.fail_keys = set(fail_keys)
        self.full_times = full_times
        self.undelivered = undelivered
        self.produced: list[tuple[str, bytes, bytes]] = []
        self._pending = []

    def produce(self, topic, key=None, value=None, on_delivery=None):
        if self.full_times:
            self.full_times -= 1
            raise BufferError("Local: Queue full")
        self.produced.append((topic, key, value))
        self._pending.append((key, on_delivery))

    def poll(self, _timeout=0):
        self._deliver()
        return 0

    def flush(self, _timeout=None):
        self._deliver()
        remaining, self.undelivered = self.undelivered, 0
        return remaining

    def list_topics(self, topic=None, timeout=None):
        if topic == "__unreachable__":
            raise KafkaException(KafkaError(KafkaError._TRANSPORT))
        meta = {t: SimpleNamespace(error=None) for t in self.topics}
        return SimpleNamespace(topics=meta)

    def _deliver(self):
        pending, self._pending = self._pending, []
        for key, callback in pending:
            err = KafkaError(KafkaError._MSG_TIMED_OUT) if key in self.fail_keys else None
            callback(err, FakeMessage(key))


# ── serializer ─────────────────────────────────────────────


def test_serialize_key_is_article_id_and_value_follows_contract():
    article = _article()
    key, value = serialize(article)

    assert key == message.make_article_id(article.url).encode()
    parsed = message.parse_message(value)
    assert parsed["url"] == article.url
    assert parsed["published_at"] == "2026-11-13T02:00:03Z"
    assert "네이버".encode("utf-8") in value  # 한글 이스케이프 없음


def test_serialize_rejects_article_breaking_contract():
    with pytest.raises(message.MessageSchemaError):
        serialize(_article(title=" "))


# ── kafka client ───────────────────────────────────────────


def test_producer_config_is_idempotent_and_waits_for_all_replicas():
    config = producer_config("localhost:9092")
    assert config["enable.idempotence"] is True
    assert config["acks"] == "all"
    assert config["bootstrap.servers"] == "localhost:9092"


def test_send_counts_delivered_and_failed():
    fake = FakeProducer(fail_keys={b"bad"})
    producer = NewsProducer("localhost:9092", TOPIC, producer=fake)

    producer.send(b"good", b"{}")
    producer.send(b"bad", b"{}")
    producer.flush()

    assert [(t, k) for t, k, _ in fake.produced] == [(TOPIC, b"good"), (TOPIC, b"bad")]
    assert (producer.stats.sent, producer.stats.delivered, producer.stats.failed) == (2, 1, 1)
    assert "bad" in producer.stats.errors[0]


def test_send_retries_once_when_local_queue_is_full():
    fake = FakeProducer(full_times=1)
    producer = NewsProducer("localhost:9092", TOPIC, producer=fake)

    producer.send(b"k", b"{}")
    producer.flush()

    assert producer.stats.delivered == 1
    assert producer.stats.failed == 0


def test_send_gives_up_when_queue_stays_full():
    producer = NewsProducer("localhost:9092", TOPIC, producer=FakeProducer(full_times=2))
    producer.send(b"k", b"{}")
    assert (producer.stats.sent, producer.stats.failed) == (0, 1)


def test_unconfirmed_messages_at_flush_count_as_failed():
    producer = NewsProducer("localhost:9092", TOPIC, producer=FakeProducer(undelivered=3))
    assert producer.flush() == 3
    assert producer.stats.failed == 3


def test_ensure_topic_passes_for_existing_topic():
    NewsProducer("localhost:9092", TOPIC, producer=FakeProducer()).ensure_topic()


def test_ensure_topic_fails_fast_for_missing_topic():
    producer = NewsProducer("localhost:9092", "news.raww", producer=FakeProducer())
    with pytest.raises(KafkaUnavailableError, match="news.raww"):
        producer.ensure_topic()


def test_ensure_topic_fails_when_broker_unreachable():
    producer = NewsProducer("localhost:9092", "__unreachable__", producer=FakeProducer())
    with pytest.raises(KafkaUnavailableError, match="cannot reach Kafka"):
        producer.ensure_topic()


def test_delta_stats_are_per_source():
    producer = NewsProducer("localhost:9092", TOPIC, producer=FakeProducer())
    producer.send(b"a", b"{}")
    producer.flush()
    before = producer.stats.snapshot()
    producer.send(b"b", b"{}")
    producer.flush()
    delta = producer.stats.since(before)
    assert (delta.sent, delta.delivered) == (1, 1)


# ── run loop ───────────────────────────────────────────────


@pytest.fixture
def fake_collect(monkeypatch):
    """수집원별로 돌려줄 기사를 정한다. failing 집합의 수집원은 예외를 낸다."""
    state = {"articles": {}, "failing": set(), "calls": []}

    def collect(source):
        state["calls"].append(source)
        if source in state["failing"]:
            raise FileNotFoundError("config/companies.yaml")
        articles = state["articles"].get(source, [])
        return articles, _stats(source, valid=len(articles))

    monkeypatch.setattr(producer_main, "collect", collect)
    return state


def test_run_once_sends_every_article_with_key(fake_collect):
    fake_collect["articles"] = {"naver_news": [_article("1"), _article("2")], "rss_a": [_article("3")]}
    fake = FakeProducer()
    producer = NewsProducer("localhost:9092", TOPIC, producer=fake)

    results = producer_main.run_once(("naver_news", "rss_a"), producer)

    assert [(r.source, r.collected, r.sent, r.delivered, r.failed) for r in results] == [
        ("naver_news", 2, 2, 2, 0),
        ("rss_a", 1, 1, 1, 0),
    ]
    for _topic, key, value in fake.produced:
        assert message.parse_message(value)["article_id"].encode() == key


def test_collect_failure_does_not_stop_next_source(fake_collect):
    fake_collect["articles"] = {"rss_a": [_article("3")]}
    fake_collect["failing"].add("naver_news")
    producer = NewsProducer("localhost:9092", TOPIC, producer=FakeProducer())

    results = producer_main.run_once(("naver_news", "rss_a"), producer)

    assert "collect failed" in results[0].collect_errors[0]
    assert results[0].sent == 0
    assert results[1].delivered == 1


def test_article_breaking_contract_is_skipped_not_sent(fake_collect):
    fake_collect["articles"] = {"naver_news": [_article("1"), _article("2", title="")]}
    fake = FakeProducer()
    producer = NewsProducer("localhost:9092", TOPIC, producer=fake)

    [result] = producer_main.run_once(("naver_news",), producer)

    assert (result.collected, result.invalid, result.sent) == (2, 1, 1)
    assert len(fake.produced) == 1


def test_delivery_failure_is_reported_per_source(fake_collect):
    bad = _article("bad")
    fake_collect["articles"] = {"naver_news": [_article("1"), bad]}
    fake = FakeProducer(fail_keys={message.make_article_id(bad.url).encode()})
    producer = NewsProducer("localhost:9092", TOPIC, producer=fake)

    [result] = producer_main.run_once(("naver_news",), producer)

    assert (result.delivered, result.failed) == (1, 1)


def test_dry_run_emits_messages_without_producer(fake_collect):
    fake_collect["articles"] = {"naver_news": [_article("1")]}
    emitted = []

    [result] = producer_main.run_once(("naver_news",), None, emit=lambda k, v: emitted.append((k, v)))

    assert result.sent == 1
    assert message.parse_message(emitted[0][1])["url"] == "https://example.com/news/1"


def test_stop_skips_remaining_sources(fake_collect):
    stop = StopController()
    stop.event.set()
    results = producer_main.run_once(("naver_news", "rss_a"), None, stop)
    assert results == []
    assert fake_collect["calls"] == []


def test_run_loop_once(fake_collect):
    runs = producer_main.run_loop(("naver_news",), None, 600, StopController(), once=True, emit=lambda k, v: None)
    assert runs == 1
    assert fake_collect["calls"] == ["naver_news"]


# ── main ───────────────────────────────────────────────────


@pytest.fixture
def isolated_main(monkeypatch):
    recorded = {}
    monkeypatch.setattr(producer_main.os, "chdir", lambda _path: None)
    monkeypatch.setattr(producer_main, "setup_logging", lambda *_a, **_k: None)
    monkeypatch.setattr(producer_main.StopController, "install", lambda self: None)

    def fake_run_loop(sources, producer, interval_seconds, stop, once=False, emit=None):
        recorded.update(sources=sources, producer=producer, interval=interval_seconds, once=once, emit=emit)
        return 1

    monkeypatch.setattr(producer_main, "run_loop", fake_run_loop)
    return recorded


def test_main_exits_with_1_when_topic_missing(isolated_main, monkeypatch):
    def missing_topic():
        raise KafkaUnavailableError("topic 'news.raw' not found")

    monkeypatch.setattr(producer_main, "NewsProducer", lambda *a, **k: SimpleNamespace(ensure_topic=missing_topic))

    assert producer_main.main(["--once"]) == 1
    assert "sources" not in isolated_main  # 수집을 시작하지 않음


def test_main_dry_run_skips_kafka(isolated_main, monkeypatch):
    def no_kafka(*_a, **_k):
        raise AssertionError("dry run must not create a Kafka producer")

    monkeypatch.setattr(producer_main, "NewsProducer", no_kafka)

    assert producer_main.main(["--once", "--dry-run", "--source", "naver_news", "--interval", "7"]) == 0
    assert isolated_main["producer"] is None
    assert isolated_main["emit"] is not None
    assert (isolated_main["sources"], isolated_main["interval"], isolated_main["once"]) == (("naver_news",), 7, True)


def test_main_rejects_non_positive_interval():
    with pytest.raises(SystemExit):
        producer_main.parse_args(["--interval", "0"])


# ── send_test_messages ─────────────────────────────────────


def test_test_messages_classify_as_expected():
    cases = send_test_messages.build_cases()
    assert [send_test_messages.check_locally(c) for c in cases] == [c.expected for c in cases]
    assert {c.expected for c in cases} == {"정상", "parse", "schema"}


def test_test_messages_repeat_and_change_share_url():
    first, repeat, changed, *_ = send_test_messages.build_cases()
    a, b, c = (json.loads(x.value) for x in (first, repeat, changed))
    assert a["url"] == b["url"] == c["url"]
    assert a["title"] == b["title"] != c["title"]


def test_run_id_makes_different_articles():
    default = json.loads(send_test_messages.build_cases()[0].value)
    other = json.loads(send_test_messages.build_cases("2")[0].value)
    assert default["url"] != other["url"]


def test_send_test_messages_dry_run(capsys):
    assert send_test_messages.main(["--dry-run"]) == 0
    assert "깨진 JSON" in capsys.readouterr().out
