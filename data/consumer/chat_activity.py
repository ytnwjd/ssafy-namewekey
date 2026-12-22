"""채팅 활동 집계: chat.events → 방 × 10분 구간마다 메시지 수 · 보낸 사람 수 → ES.

Flink 없이도 테스트할 수 있게 계산만 모았다. 잡 구성은 consumer/chat_activity_job.py.

- 구간은 메시지를 보낸 시각(occurred_at) 기준이다. 늦게 와도 원래 구간에 들어간다.
- 발행기는 최소 한 번 보내므로 같은 이벤트가 다시 올 수 있다. (방, 구간) 상태에
  이미 센 event_id를 두고 한 번만 센다.
- ES 문서 id는 "방-구간"이라 같은 구간을 몇 번 다시 써도 결과가 같다 (덮어쓰기).
- (방, 구간) 상태는 마지막으로 쓴 뒤 STATE_TTL이 지나면 지워진다. 상태가 지워진 구간에
  이벤트가 오면 1부터 다시 세어 ES의 기존 집계를 덮어쓰므로, 구간이 끝난 지
  LATE_LIMIT(STATE_TTL보다 짧게)가 지난 이벤트는 세지 않고 버린다.
  상태는 구간 시작 뒤에야 쓰이므로 구간 시작 + STATE_TTL까지는 남아 있고,
  LATE_LIMIT 안에 온 이벤트의 구간 상태는 지워지지 않았다.
  잡을 처음 띄울 때 토픽에 쌓여 있던 오래된 이벤트도 같은 이유로 세지 않는다.
- 이벤트에는 본문 · 이름이 없다. 보낸 사람 id는 Flink 상태에만 두고 ES에는 수만 쓴다.
"""

from __future__ import annotations

import json
import logging
from datetime import datetime, timedelta, timezone

logger = logging.getLogger(__name__)

EVENT_TYPE = "chat.message.created"
BUCKET = timedelta(minutes=10)
# (방, 구간) 상태를 지우는 시간 (Flink state TTL, 처리 시각 기준)
STATE_TTL = timedelta(days=2)
# 구간이 끝난 뒤 이만큼 지나 도착한 이벤트는 버린다. BUCKET + LATE_LIMIT < STATE_TTL이어야 한다
LATE_LIMIT = timedelta(days=1)
INDEX = "wekey-chat-activity"
ROOM_TYPE_LABELS = {"all": "반 전체방", "company": "기업방", "topic": "주제방"}

MAPPINGS = {
    "dynamic": "strict",
    "properties": {
        "room_id": {"type": "keyword"},
        "room_name": {"type": "keyword"},
        "room_type": {"type": "keyword"},
        "class_id": {"type": "keyword"},
        "bucket_start": {"type": "date"},
        "message_count": {"type": "integer"},
        "sender_count": {"type": "integer"},
        "updated_at": {"type": "date"},
    },
}

_REQUIRED = ("room_id", "class_id", "sender_id", "room_type", "room_name")


class InvalidEvent(ValueError):
    """집계할 수 없는 이벤트."""


def _parse_time(value: str) -> datetime:
    if not isinstance(value, str):
        raise InvalidEvent(f"시각이 문자열이 아님: {type(value).__name__}")
    moment = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if moment.tzinfo is None:
        raise InvalidEvent(f"시간대가 없는 시각: {value}")
    return moment.astimezone(timezone.utc)


def parse_event(raw: str | bytes) -> dict:
    """Envelope를 검사해 집계에 쓰는 값만 꺼낸다. 맞지 않으면 InvalidEvent."""
    try:
        envelope = json.loads(raw)
    except (TypeError, ValueError) as exc:
        raise InvalidEvent(f"JSON이 아님: {exc}") from exc
    if not isinstance(envelope, dict) or envelope.get("event_type") != EVENT_TYPE:
        raise InvalidEvent("chat.message.created가 아님")
    payload = envelope.get("payload")
    if not isinstance(payload, dict) or not envelope.get("event_id"):
        raise InvalidEvent("event_id 또는 payload 없음")
    missing = [field for field in _REQUIRED if payload.get(field) in (None, "")]
    if missing:
        raise InvalidEvent(f"payload에 없는 값: {missing}")
    try:
        occurred_at = _parse_time(envelope["occurred_at"])
    except (KeyError, TypeError, ValueError) as exc:
        raise InvalidEvent(f"occurred_at이 잘못됨: {exc}") from exc
    return {
        "event_id": str(envelope["event_id"]),
        "occurred_at": occurred_at,
        **{field: str(payload[field]) for field in _REQUIRED},
    }


def try_parse(raw: str | bytes) -> str | None:
    """잡에서 쓰는 형태: 맞으면 JSON 문자열, 아니면 로그만 남기고 None."""
    try:
        event = parse_event(raw)
    except InvalidEvent as exc:
        logger.warning("chat event 건너뜀: %s", exc)
        return None
    return json.dumps({**event, "occurred_at": event["occurred_at"].isoformat()})


def bucket_start(moment: datetime) -> datetime:
    """10분 구간 시작 (UTC)."""
    moment = moment.astimezone(timezone.utc)
    return moment.replace(minute=moment.minute - moment.minute % 10, second=0, microsecond=0)


def state_key(event: dict) -> str:
    """Flink key: 방과 구간. 상태가 (방, 구간)마다 따로 생긴다."""
    occurred_at = event["occurred_at"]
    if isinstance(occurred_at, str):
        occurred_at = _parse_time(occurred_at)
    return f"{event['room_id']}|{bucket_start(occurred_at):%Y%m%d%H%M}"


def is_too_late(occurred_at: datetime, now: datetime) -> bool:
    """구간이 끝난 지 LATE_LIMIT가 지났는지. 그 구간 상태는 이미 지워졌을 수 있다."""
    return bucket_start(occurred_at) + BUCKET + LATE_LIMIT <= now


def apply_event(state: dict | None, event: dict, now: datetime | None = None):
    """(방, 구간) 상태에 이벤트를 더한다. (다음 상태, ES 문서 또는 None)을 돌려준다.

    이미 센 event_id거나 너무 늦게 온 이벤트면 상태를 그대로 두고 문서를 내지 않는다.
    """
    now = now or datetime.now(timezone.utc)
    occurred_at = event["occurred_at"]
    if isinstance(occurred_at, str):
        occurred_at = _parse_time(occurred_at)
    if is_too_late(occurred_at, now):
        logger.warning(
            "chat event 버림: 구간이 끝난 지 %s 넘게 지남 (event_id=%s, occurred_at=%s)",
            LATE_LIMIT,
            event["event_id"],
            occurred_at.isoformat(),
        )
        return state, None
    state = state or {"event_ids": [], "senders": []}
    if event["event_id"] in state["event_ids"]:
        return state, None
    senders = state["senders"]
    if event["sender_id"] not in senders:
        senders = [*senders, event["sender_id"]]
    next_state = {"event_ids": [*state["event_ids"], event["event_id"]], "senders": senders}
    start = bucket_start(occurred_at)
    doc = {
        "room_id": event["room_id"],
        "room_name": event["room_name"],
        "room_type": ROOM_TYPE_LABELS.get(event["room_type"], event["room_type"]),
        "class_id": event["class_id"],
        "bucket_start": start.isoformat(),
        "message_count": len(next_state["event_ids"]),
        "sender_count": len(senders),
        "updated_at": now.isoformat(),
    }
    return next_state, doc


def doc_id(doc: dict) -> str:
    """같은 (방, 구간)은 같은 문서를 덮어쓴다."""
    start = datetime.fromisoformat(doc["bucket_start"])
    return f"{doc['room_id']}-{start:%Y%m%d%H%M}"


class EsWriter:
    """ES에 문서를 덮어쓴다. 실패하면 예외를 내 Flink가 체크포인트부터 다시 돌게 한다."""

    def __init__(self, es_url: str, index: str = INDEX, session=None, timeout: float = 10):
        self.es_url = es_url.rstrip("/")
        self.index = index
        self.session = session
        self.timeout = timeout

    def _session(self):
        if self.session is None:
            import requests

            self.session = requests.Session()
        return self.session

    def ensure_index(self) -> None:
        """인덱스가 없으면 매핑과 함께 만든다."""
        session = self._session()
        url = f"{self.es_url}/{self.index}"
        if session.head(url, timeout=self.timeout).status_code == 200:
            return
        response = session.put(
            url,
            json={
                "settings": {"number_of_shards": 1, "number_of_replicas": 0},
                "mappings": MAPPINGS,
            },
            timeout=self.timeout,
        )
        # 다른 TaskManager가 먼저 만들었으면 400 resource_already_exists
        if response.status_code >= 400 and "resource_already_exists" not in response.text:
            raise RuntimeError(
                f"ES 인덱스 만들기 실패: {response.status_code} {response.text[:200]}"
            )

    def write(self, doc: dict) -> str:
        response = self._session().put(
            f"{self.es_url}/{self.index}/_doc/{doc_id(doc)}", json=doc, timeout=self.timeout
        )
        if response.status_code >= 300:
            raise RuntimeError(f"ES 쓰기 실패: {response.status_code} {response.text[:200]}")
        return doc_id(doc)
