"""채팅 활동 집계 계산 테스트 (Flink · ES 없이)."""

import json
from datetime import datetime, timedelta, timezone

import pytest

from consumer.chat_activity import (
    BUCKET,
    LATE_LIMIT,
    MAPPINGS,
    STATE_TTL,
    EsWriter,
    InvalidEvent,
    apply_event,
    bucket_start,
    doc_id,
    parse_event,
    state_key,
    try_parse,
)
from consumer.chat_activity_job import parse_args

NOW = datetime(2026, 12, 21, 6, 0, tzinfo=timezone.utc)


def envelope(event_id="e1", occurred_at="2026-12-21T05:03:12.345Z", sender_id="11", **payload):
    body = {
        "message_id": "101",
        "room_id": "7",
        "class_id": "3",
        "sender_id": sender_id,
        "room_type": "all",
        "room_name": "16기 대전 5반 전체",
        **payload,
    }
    return json.dumps(
        {
            "event_id": event_id,
            "event_type": "chat.message.created",
            "schema_version": 1,
            "source": "django",
            "occurred_at": occurred_at,
            "produced_at": "2026-12-21T05:03:12.400Z",
            "payload": body,
        }
    )


def event(**kwargs):
    return parse_event(envelope(**kwargs))


# ── 이벤트 검사 ──


def test_parse_event_keeps_only_aggregate_fields():
    parsed = event()

    assert parsed == {
        "event_id": "e1",
        "occurred_at": datetime(2026, 12, 21, 5, 3, 12, 345000, tzinfo=timezone.utc),
        "room_id": "7",
        "class_id": "3",
        "sender_id": "11",
        "room_type": "all",
        "room_name": "16기 대전 5반 전체",
    }


@pytest.mark.parametrize(
    "raw",
    [
        "not json",
        json.dumps({"event_type": "chat.room.created", "event_id": "x", "payload": {}}),
        envelope(room_id=""),
        envelope(occurred_at="2026-12-21T05:03:12"),  # 시간대 없음
        envelope(occurred_at="어제"),
        envelope(occurred_at=1766293392),  # 숫자 (epoch)
        envelope(occurred_at=None),
        envelope(occurred_at=["2026-12-21T05:03:12Z"]),
    ],
)
def test_parse_event_rejects_bad_envelopes(raw):
    with pytest.raises(InvalidEvent):
        parse_event(raw)


def test_try_parse_returns_none_for_bad_event_and_json_for_good_one():
    assert try_parse("not json") is None
    # 숫자 시각도 예외로 잡이 멈추지 않고 건너뛴다
    assert try_parse(envelope(occurred_at=1766293392)) is None
    assert json.loads(try_parse(envelope()))["occurred_at"] == "2026-12-21T05:03:12.345000+00:00"


# ── 구간 · 키 ──


@pytest.mark.parametrize(
    ("moment", "expected"),
    [
        (datetime(2026, 12, 21, 5, 0, tzinfo=timezone.utc), "05:00"),
        (datetime(2026, 12, 21, 5, 9, 59, tzinfo=timezone.utc), "05:00"),
        (datetime(2026, 12, 21, 5, 10, tzinfo=timezone.utc), "05:10"),
        (datetime.fromisoformat("2026-12-21T14:59:00+09:00"), "05:50"),
    ],
)
def test_bucket_start_floors_to_ten_minutes_in_utc(moment, expected):
    assert f"{bucket_start(moment):%H:%M}" == expected
    assert bucket_start(moment).tzinfo == timezone.utc


def test_state_key_separates_rooms_and_buckets():
    assert state_key(event()) == "7|202612210500"
    assert state_key(event(room_id="8")) == "8|202612210500"
    assert state_key(event(occurred_at="2026-12-21T05:10:00Z")) == "7|202612210510"
    # 잡 안에서는 JSON 문자열로 다시 읽은 이벤트가 온다
    assert state_key(json.loads(try_parse(envelope()))) == "7|202612210500"


# ── 집계 ──


def test_counts_messages_and_distinct_senders():
    state, first = apply_event(None, event(event_id="e1", sender_id="11"), NOW)
    state, second = apply_event(state, event(event_id="e2", sender_id="12"), NOW)
    state, third = apply_event(state, event(event_id="e3", sender_id="11"), NOW)

    assert first["message_count"] == 1 and first["sender_count"] == 1
    assert second["message_count"] == 2 and second["sender_count"] == 2
    assert third["message_count"] == 3 and third["sender_count"] == 2
    assert third["bucket_start"] == "2026-12-21T05:00:00+00:00"
    assert third["room_type"] == "반 전체방"
    assert "sender_id" not in third and "11" not in json.dumps(third)


def test_same_event_again_is_not_counted():
    state, _ = apply_event(None, event(event_id="e1"), NOW)
    again, doc = apply_event(state, event(event_id="e1"), NOW)

    assert doc is None
    assert again == state
    _, doc = apply_event(again, event(event_id="e2"), NOW)
    assert doc["message_count"] == 2


def test_late_event_goes_to_its_own_bucket():
    # 05:59에 보낸 메시지가 06:05에 도착해도 05:50 구간이다
    late = event(occurred_at="2026-12-21T05:59:30Z")

    _, doc = apply_event(None, late, datetime(2026, 12, 21, 6, 5, tzinfo=timezone.utc))

    assert doc["bucket_start"] == "2026-12-21T05:50:00+00:00"


def test_event_after_late_limit_is_dropped_without_overwriting_es():
    # 05:00 구간에 3건을 센 뒤 상태가 TTL로 지워진 상황: 늦게 온 이벤트가 1건으로 덮어쓰면 안 된다
    expired = NOW + STATE_TTL
    late = event(event_id="late", occurred_at="2026-12-21T05:03:00Z")

    state, doc = apply_event(None, late, expired)

    assert doc is None
    assert state is None


def test_late_limit_boundary():
    # 구간(05:00~05:10)이 끝나고 LATE_LIMIT 직전까지는 센다
    end = datetime(2026, 12, 21, 5, 10, tzinfo=timezone.utc)

    _, doc = apply_event(None, event(), end + LATE_LIMIT - timedelta(seconds=1))
    assert doc["message_count"] == 1
    _, doc = apply_event(None, event(), end + LATE_LIMIT)
    assert doc is None


def test_state_outlives_the_late_limit():
    # 받는 마지막 순간에도 그 구간의 상태가 TTL로 지워지기 전이어야 한다
    assert BUCKET + LATE_LIMIT < STATE_TTL


def test_doc_id_is_room_and_bucket():
    _, doc = apply_event(None, event(), NOW)

    assert doc_id(doc) == "7-202612210500"


def test_doc_fields_match_strict_mapping():
    _, doc = apply_event(None, event(), NOW)

    assert set(doc) == set(MAPPINGS["properties"])


# ── ES 쓰기 ──


class FakeResponse:
    def __init__(self, status_code, text=""):
        self.status_code = status_code
        self.text = text


class FakeSession:
    def __init__(self, head=404, put=None):
        self.head_status = head
        self.put_responses = list(put or [])
        self.calls = []

    def head(self, url, timeout):
        self.calls.append(("HEAD", url, None))
        return FakeResponse(self.head_status)

    def put(self, url, json, timeout):
        self.calls.append(("PUT", url, json))
        return self.put_responses.pop(0) if self.put_responses else FakeResponse(200)


def test_writer_creates_index_with_mapping_when_missing():
    session = FakeSession(head=404)

    EsWriter("http://es:9200/", session=session).ensure_index()

    method, url, body = session.calls[-1]
    assert (method, url) == ("PUT", "http://es:9200/wekey-chat-activity")
    assert body["mappings"] == MAPPINGS


def test_writer_skips_existing_index_and_tolerates_race():
    session = FakeSession(head=200)
    EsWriter("http://es:9200", session=session).ensure_index()
    assert [c[0] for c in session.calls] == ["HEAD"]

    raced = FakeSession(head=404, put=[FakeResponse(400, "resource_already_exists_exception")])
    EsWriter("http://es:9200", session=raced).ensure_index()


def test_writer_overwrites_doc_by_room_bucket_and_raises_on_failure():
    _, doc = apply_event(None, event(), NOW)
    session = FakeSession()
    writer = EsWriter("http://es:9200", session=session)

    assert writer.write(doc) == "7-202612210500"
    assert session.calls[-1][1] == "http://es:9200/wekey-chat-activity/_doc/7-202612210500"

    failing = EsWriter("http://es:9200", session=FakeSession(put=[FakeResponse(503, "down")]))
    with pytest.raises(RuntimeError):
        failing.write(doc)


def test_job_args_have_local_defaults():
    args = parse_args([])

    assert args.topic == "chat.events"
    assert args.index == "wekey-chat-activity"
    assert parse_args(["--es-url", "http://es:9200"]).es_url == "http://es:9200"
