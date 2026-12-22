"""Offline metadata checks and optional live one-hour metadata acquisition."""
import gzip
import hashlib
import json
import os
import sys
import tempfile
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "airflow/dags"))
from gharchive_metadata import resolve


class MockResponse:
    status_code = 200

    def __init__(self, body):
        self.body = body

    def json(self):
        return self.body


class MockSession:
    def __init__(self, body):
        self.body = body
        self.calls = 0

    def post(self, url, **kwargs):
        self.calls += 1
        assert url == "https://api.github.com/graphql"
        assert kwargs["verify"] is True
        assert kwargs["allow_redirects"] is False
        assert "Authorization" in kwargs["headers"]
        return MockResponse(self.body)


def offline():
    data = {
        "r0": {"databaseId": 1, "isPrivate": False, "primaryLanguage": {"name": "Python"}},
        "r1": {"databaseId": 999, "isPrivate": False, "primaryLanguage": {"name": "Go"}},
        "r2": {"databaseId": 3, "isPrivate": True, "primaryLanguage": {"name": "Secret"}},
        "r3": None,
        "r4": {"databaseId": 5, "isPrivate": False, "primaryLanguage": None},
        "rateLimit": {"cost": 1, "remaining": 4900},
    }
    session = MockSession({"data": data, "errors": [{"type": "NOT_FOUND", "path": ["r3"]}]})
    candidates = [(i, f"owner/repo{i}") for i in range(1, 6)]
    with tempfile.TemporaryDirectory() as d:
        options = dict(cache_path=Path(d) / "cache.sqlite3", token="fixture",
                       session=session, pause=0, sleep=lambda _: None)
        result, stats = resolve(candidates, **options, clock=lambda: 100)
        assert result == {1: "Python"} and stats["confirmed"] == 5
        result, stats = resolve(candidates, **options, clock=lambda: 101)
        assert result == {1: "Python"} and stats["requests"] == 0 and session.calls == 1
        # Transient failure keeps old verified public metadata.
        session.body = {"errors": [{"type": "RATE_LIMITED"}]}
        result, stats = resolve(candidates, **options, clock=lambda: 8 * 86400)
        assert result == {1: "Python"} and stats["stale_used"] == 1 and stats["rate_stopped"]
        # Explicit not-found clears the stale known value.
        session.body = {"data": {"r0": None, "rateLimit": {"remaining": 500}},
                        "errors": [{"type": "NOT_FOUND", "path": ["r0"]}]}
        result, stats = resolve(candidates[:1], **options, clock=lambda: 8 * 86400 + 1)
        assert result == {} and stats["confirmed"] == 1
        # Do not use previous cache if name changes.
        result, _ = resolve([(1, "other/new")], **dict(options, token=""), clock=lambda: 8 * 86400 + 2)
        assert result == {}
    print("METADATA_UNIT=PASS", flush=True)


def live(raw, output):
    expected = "cbac5e5ef6f379116fb9051c585db5dcb97464d556747813b882b571584e3a49"
    assert hashlib.sha256(raw.read_bytes()).hexdigest() == expected
    latest, counts, ids = {}, Counter(), set()
    with gzip.open(raw, "rt", encoding="utf8") as f:
        for line in f:
            e = json.loads(line)
            if e["id"] in ids:
                continue
            ids.add(e["id"])
            rid, name = e["repo"]["id"], e["repo"]["name"]
            counts[rid] += 1
            latest[rid] = max(latest.get(rid, ("", "")), (e["created_at"], name))
    assert len(ids) == 4335 and len(latest) == 3380
    candidates = [(rid, latest[rid][1]) for rid in sorted(counts, key=lambda r: (-counts[r], r))]
    if not os.getenv("GHARCHIVE_GITHUB_TOKEN", "").strip():
        raise RuntimeError("GHARCHIVE_GITHUB_TOKEN is not set")
    labels, stats = resolve(candidates, cache_path=output / "cache.sqlite3")
    print("LIVE_METADATA", json.dumps(stats), flush=True)
    assert labels, "No verified languages from API/cache"
    # A cache-only pass verifies persistence without API retries or additional quota.
    cached, replay = resolve(candidates, cache_path=output / "cache.sqlite3", token="")
    assert replay["requests"] == 0 and cached == labels
    print("CACHE_REPLAY", json.dumps(replay), flush=True)
    report = {"labels": labels, "candidates": dict(candidates), "stats": stats}
    (output / "labels.json").write_text(json.dumps(report), encoding="utf8")
    print("GH_LIVE_METADATA=PASS", flush=True)


if __name__ == "__main__":
    offline()
    if len(sys.argv) == 3:
        live(Path(sys.argv[1]), Path(sys.argv[2]))
