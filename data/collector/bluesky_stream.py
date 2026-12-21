"""Bluesky Jetstream WebSocket 연결 및 이벤트 수신."""

import json
from urllib.parse import urlencode

from collector.bluesky_jetstream import POST_COLLECTION


DEFAULT_ENDPOINT = (
    "wss://jetstream2.us-east.bsky.network/subscribe"
)


def build_stream_url(
    endpoint: str = DEFAULT_ENDPOINT,
    cursor: int | None = None,
) -> str:
    """게시글 구독 URL을 생성한다."""
    if "?" in endpoint or "#" in endpoint:
        raise ValueError("endpoint must not contain query or fragment")

    params = {"wantedCollections": POST_COLLECTION}

    if cursor is not None:
        if type(cursor) is not int or cursor < 0:
            raise ValueError("cursor must be a non-negative integer")
        params["cursor"] = str(cursor)

    return f"{endpoint}?{urlencode(params)}"


def decode_event(raw: str | bytes) -> dict:
    """WebSocket JSON 프레임을 이벤트 객체로 변환한다."""
    event = json.loads(raw)

    if not isinstance(event, dict):
        raise ValueError("Jetstream event must be an object")

    return event


async def stream_events(
    endpoint: str = DEFAULT_ENDPOINT,
    cursor: int | None = None,
):
    """연결이 유지되는 동안 Jetstream 이벤트를 반환한다."""
    from websockets.asyncio.client import connect

    url = build_stream_url(endpoint, cursor)

    async with connect(
        url,
        open_timeout=10,
        ping_interval=20,
        ping_timeout=20,
        max_size=1_048_576,
    ) as websocket:
        async for raw in websocket:
            yield decode_event(raw)
