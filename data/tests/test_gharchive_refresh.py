import gzip
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

DATA = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(DATA / "airflow/dags"), str(DATA / "gharchive")]

import refresh  # noqa: E402

END = datetime(2026, 12, 23, 1, tzinfo=timezone.utc)
HOUR = timedelta(hours=1)


def test_latest_end_steps_back_to_newest_published_hour():
    now = END + timedelta(hours=1, minutes=37)
    assert refresh.latest_end(now, lambda hour: hour < END) == END


def test_latest_end_gives_up_when_source_is_down():
    with pytest.raises(RuntimeError):
        refresh.latest_end(END, lambda hour: False)


def test_window_is_the_48_hours_before_end():
    hours = refresh.window(END)
    assert len(hours) == 48
    assert (hours[0], hours[-1]) == (END - 48 * HOUR, END - HOUR)


def test_prune_keeps_only_the_window(tmp_path):
    def make(hour):
        raw = tmp_path / refresh.raw_path(hour).lstrip("/")
        raw.parent.mkdir(parents=True, exist_ok=True)
        raw.write_bytes(b"x")
        parquet = tmp_path / f"processed/gharchive/v2/{hour:%Y%m%d%H}"
        parquet.mkdir(parents=True)
        return raw, parquet

    old = make(END - 49 * HOUR)
    kept = make(END - 48 * HOUR) + make(END - HOUR)
    cache = tmp_path / "cache.sqlite3"
    cache.write_bytes(b"x")

    refresh.prune(tmp_path, END)

    assert not any(path.exists() for path in old)
    assert all(path.exists() for path in kept)
    assert cache.exists()


class FakeResponse:
    def __init__(self, body):
        self.body = body

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def raise_for_status(self):
        pass

    def iter_content(self, size):
        yield self.body


def test_download_rejects_truncated_archive(tmp_path, monkeypatch):
    body = gzip.compress(b'{"id": "1"}\n' + bytes(range(256)) * 500)
    target = tmp_path / refresh.raw_path(END).lstrip("/")

    monkeypatch.setattr(refresh.requests, "get", lambda *a, **k: FakeResponse(body[:-20]))
    with pytest.raises(EOFError):
        refresh.download(END, tmp_path)
    assert not target.exists()

    monkeypatch.setattr(refresh.requests, "get", lambda *a, **k: FakeResponse(body))
    refresh.download(END, tmp_path)
    assert target.read_bytes() == body


def test_lookup_refuses_empty_languages():
    with pytest.raises(RuntimeError):
        refresh.lookup_languages([(1, "a/b")], lambda candidates: ({}, {}))
    assert refresh.lookup_languages([(1, "a/b")], lambda c: ({1: "Python"}, {}))[0] == {1: "Python"}
