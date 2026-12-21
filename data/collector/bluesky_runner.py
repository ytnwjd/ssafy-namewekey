"""Jetstream 재연결 및 처리 완료 커서 관리."""

import asyncio
import logging
import random
from contextlib import aclosing

from collector.bluesky_cursor import CursorStore
from collector.bluesky_stream import stream_events


logger = logging.getLogger(__name__)


async def run_stream(
    store,
    handle_event,
    *,
    stream_factory=stream_events,
    sleep=asyncio.sleep,
    connection_errors=None,
):
    if connection_errors is None:
        from websockets.exceptions import ConnectionClosed

        connection_errors = (OSError, TimeoutError, ConnectionClosed)

    cursor = store.load()
    delay = 1.0

    while True:
        # 경계 시각의 이벤트 재수신을 허용한다.
        resume_cursor = max(0, cursor - 1) if cursor is not None else None

        async with aclosing(stream_factory(cursor=resume_cursor)) as events:
            while True:
                try:
                    event = await anext(events)

                except StopAsyncIteration:
                    break

                except connection_errors as exc:
                    logger.warning(
                        "Jetstream connection interrupted: %s",
                        type(exc).__name__,
                    )
                    break

                timestamp = event.get("time_us")

                if type(timestamp) is not int or timestamp < 0:
                    raise ValueError("invalid Jetstream time_us")

                # Kafka 발행 대상은 ACK 완료 후 반환해야 한다.
                await handle_event(event)

                next_cursor = max(cursor or 0, timestamp)
                store.save(next_cursor)
                cursor = next_cursor
                delay = 1.0

        await sleep(random.uniform(0, delay))
        delay = min(delay * 2, 30.0)
