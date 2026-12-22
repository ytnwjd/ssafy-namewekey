import unittest
from unittest.mock import AsyncMock, MagicMock, patch

from collector.run_bluesky import run_collector


class BlueskyEntrypointTests(unittest.IsolatedAsyncioTestCase):

    async def test_runner_connected_and_flushed(self):
        publisher = MagicMock()
        publisher.producer.flush.return_value = 0

        with (
            patch(
                "collector.run_bluesky.create_producer",
                return_value=publisher,
            ) as create,
            patch(
                "collector.run_bluesky.run_stream",
                new_callable=AsyncMock,
            ) as runner,
        ):
            await run_collector(
                "localhost:9092",
                "test-cursor.txt",
                "wss://example.com/subscribe",
            )

        create.assert_called_once_with("localhost:9092")
        runner.assert_awaited_once()
        self.assertIs(
            runner.await_args.args[1],
            publisher.handle_event,
        )
        publisher.producer.flush.assert_called_once_with(10)

    async def test_flush_on_runner_failure(self):
        publisher = MagicMock()
        publisher.producer.flush.return_value = 0

        with (
            patch(
                "collector.run_bluesky.create_producer",
                return_value=publisher,
            ),
            patch(
                "collector.run_bluesky.run_stream",
                new_callable=AsyncMock,
                side_effect=RuntimeError("delivery failed"),
            ),
        ):
            with self.assertRaisesRegex(
                RuntimeError, "delivery failed"
            ):
                await run_collector(
                    "localhost:9092",
                    "test-cursor.txt",
                    "wss://example.com/subscribe",
                )

        publisher.producer.flush.assert_called_once_with(10)


if __name__ == "__main__":
    unittest.main()
