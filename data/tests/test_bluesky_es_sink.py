import io
import json
import unittest
from urllib.error import HTTPError
from urllib.parse import parse_qs, urlparse

from consumer.bluesky_es_sink import build_request, persist_count


class SinkTests(unittest.TestCase):
    def test_version_and_absolute_count(self):
        req = build_request("http://localhost:9200", "101", "1h", 0, 7)
        query = parse_qs(urlparse(req.full_url).query)
        self.assertEqual(query["version"], ["8"])
        self.assertEqual(query["version_type"], ["external_gte"])
        self.assertEqual(json.loads(req.data)["mention_count"], 7)

    def test_success(self):
        def opener(request, timeout):
            return io.BytesIO(b'{"result":"created"}')

        self.assertEqual(
            persist_count("http://localhost:9200", "101", "1h", 0, 7,
                          opener=opener),
            "written",
        )

    def test_old_version(self):
        def opener(request, timeout):
            raise HTTPError(
                request.full_url, 409, "Conflict", {},
                io.BytesIO(
                    b'{"error":{"type":"version_conflict_engine_exception"}}'
                ),
            )

        self.assertEqual(
            persist_count("http://localhost:9200", "101", "1h", 0, 3,
                          opener=opener),
            "stale",
        )

    def test_server_failure_propagates(self):
        def opener(request, timeout):
            raise HTTPError(request.full_url, 503, "Unavailable", {}, None)

        with self.assertRaises(HTTPError):
            persist_count("http://localhost:9200", "101", "1h", 0, 7,
                          opener=opener)
