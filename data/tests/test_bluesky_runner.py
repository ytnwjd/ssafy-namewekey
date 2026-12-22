import tempfile
import unittest
from pathlib import Path

from collector.bluesky_cursor import CursorStore
from collector.bluesky_runner import run_stream


class CursorTests(unittest.TestCase):

    def test_save_and_load(self):
        with tempfile.TemporaryDirectory() as directory:
            store = CursorStore(Path(directory) / "cursor.txt")

            self.assertIsNone(store.load())
            store.save(123456)
            self.assertEqual(store.load(), 123456)

    def test_invalid_cursor_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            store = CursorStore(Path(directory) / "cursor.txt")

            with self.assertRaises(ValueError):
                store.save(True)

    def test_corrupt_cursor_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "cursor.txt"
            path.write_text("broken", encoding="utf-8")

            with self.assertRaises(ValueError):
                CursorStore(path).load()


class RunnerTests(unittest.IsolatedAsyncioTestCase):

    async def test_cursor_saved_after_processing(self):
        with tempfile.TemporaryDirectory() as directory:
            store = CursorStore(Path(directory) / "cursor.txt")

            async def fake_stream(cursor=None):
                yield {"time_us": 100}

            async def handle(event):
                self.assertIsNone(store.load())

            async def stop(delay):
                raise StopAsyncIteration

            with self.assertRaises(StopAsyncIteration):
                await run_stream(
                    store,
                    handle,
                    stream_factory=fake_stream,
                    sleep=stop,
                    connection_errors=(ConnectionError,),
                )

            self.assertEqual(store.load(), 100)

    async def test_failed_processing_does_not_advance_cursor(self):
        with tempfile.TemporaryDirectory() as directory:
            store = CursorStore(Path(directory) / "cursor.txt")
            store.save(50)

            async def fake_stream(cursor=None):
                yield {"time_us": 100}

            async def handle(event):
                raise RuntimeError("Kafka ACK failed")

            with self.assertRaises(RuntimeError):
                await run_stream(
                    store,
                    handle,
                    stream_factory=fake_stream,
                    connection_errors=(ConnectionError,),
                )

            self.assertEqual(store.load(), 50)

    async def test_reconnect_uses_saved_cursor(self):
        with tempfile.TemporaryDirectory() as directory:
            store = CursorStore(Path(directory) / "cursor.txt")
            cursors = []

            async def fake_stream(cursor=None):
                cursors.append(cursor)

                if len(cursors) == 1:
                    yield {"time_us": 100}
                    raise ConnectionError("disconnected")

                yield {"time_us": 200}

            async def handle(event):
                pass

            async def stop_after_reconnect(delay):
                if len(cursors) >= 2:
                    raise RuntimeError("test finished")

            with self.assertRaisesRegex(RuntimeError, "test finished"):
                await run_stream(
                    store,
                    handle,
                    stream_factory=fake_stream,
                    sleep=stop_after_reconnect,
                    connection_errors=(ConnectionError,),
                )

            self.assertEqual(cursors, [None, 99])
            self.assertEqual(store.load(), 200)


if __name__ == "__main__":
    unittest.main()
