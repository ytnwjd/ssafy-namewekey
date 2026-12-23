"""Bluesky Jetstream 수집기 실행 진입점."""

import argparse
import asyncio
import logging

from collector.bluesky_cursor import CursorStore
from collector.bluesky_runner import run_stream
from producer.bluesky_producer import create_producer


async def run_collector(
    bootstrap_servers: str,
    cursor_file: str,
    endpoint: str,
    topic: str | None = None,
) -> None:
    publisher = (
        create_producer(bootstrap_servers)
        if topic is None
        else create_producer(bootstrap_servers, topic=topic)
    )
    store = CursorStore(cursor_file)

    try:
        await run_stream(
            store,
            publisher.handle_event,
            cursor_flush_interval=1.0,
            stream_factory=lambda cursor: stream_events(
                endpoint=endpoint,
                cursor=cursor,
            ),
        )
    finally:
        remaining = await asyncio.to_thread(
            publisher.producer.flush, 10
        )
        if remaining:
            logging.warning(
                "Kafka messages still pending at shutdown: %s",
                remaining,
            )


def main() -> None:
    from collector.bluesky_stream import DEFAULT_ENDPOINT

    parser = argparse.ArgumentParser(
        description="Bluesky Jetstream collector"
    )
    parser.add_argument("--bootstrap-servers", required=True)
    parser.add_argument("--cursor-file", required=True)
    parser.add_argument("--endpoint", default=DEFAULT_ENDPOINT)
    parser.add_argument("--topic", default="bluesky.raw")

    args = parser.parse_args()

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
    )

    try:
        asyncio.run(run_collector(
            args.bootstrap_servers,
            args.cursor_file,
            args.endpoint,
            args.topic,
        ))
    except KeyboardInterrupt:
        logging.info("Bluesky collector stopped")


from collector.bluesky_stream import stream_events


if __name__ == "__main__":
    main()
