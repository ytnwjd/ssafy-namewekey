import unittest
from unittest.mock import patch

from consumer.bluesky_window_sink import (
    ElasticsearchWindowWriter,
    persist_window,
)


class WindowSinkTests(unittest.TestCase):
    @patch("consumer.bluesky_window_sink.persist_count")
    def test_persist_absolute_count(self, persist):
        persist.return_value = "written"
        row = ("101", "1h", 0, 7, 1234)

        self.assertEqual(
            persist_window(row, "http://localhost:9200"),
            "written",
        )
        persist.assert_called_once_with(
            "http://localhost:9200", "101", "1h", 0, 7
        )

    @patch("consumer.bluesky_window_sink.persist_count")
    def test_stale_result(self, persist):
        persist.return_value = "stale"

        writer = ElasticsearchWindowWriter("http://localhost:9200")
        self.assertIn("status=stale", writer(("101", "24h", 0, 3, 1234)))

    @patch("consumer.bluesky_window_sink.persist_count")
    def test_failure_propagates(self, persist):
        persist.side_effect = OSError("ES unavailable")

        writer = ElasticsearchWindowWriter("http://localhost:9200")

        with self.assertRaises(OSError):
            writer(("101", "1h", 0, 7, 1234))


if __name__ == "__main__":
    unittest.main()
