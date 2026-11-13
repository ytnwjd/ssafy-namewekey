"""Unit checks for repository hashing and database retry classification."""

from datetime import datetime, timezone

import psycopg
import pytest

from common.config import Settings
from common.models import Article, CollectStats, SaveResult
from storage import db
from storage.db import is_transient_error
from storage.repository import _content_hash, _run_status, save


def test_content_hash_is_stable():
    assert _content_hash("title", "summary") == _content_hash("title", "summary")


def test_content_hash_distinguishes_missing_and_empty_summary():
    assert _content_hash("title", None) != _content_hash("title", "")


def test_only_transient_connection_errors_are_retryable():
    assert is_transient_error(psycopg.OperationalError("connection unavailable"))
    assert not is_transient_error(psycopg.errors.UniqueViolation("duplicate"))


def test_get_connection_retries_transient_failure_then_connects(monkeypatch):
    settings = Settings(
        naver_client_id=None,
        naver_client_secret=None,
        collect_interval_seconds=600,
        log_level="INFO",
        postgres_host="localhost",
        postgres_port=5432,
        postgres_db="news",
        postgres_user="news",
        postgres_password="test-password",
    )
    connection = object()
    calls = []

    def fake_connect(**kwargs):
        calls.append(kwargs)
        if len(calls) == 1:
            raise psycopg.OperationalError("temporary connection failure")
        return connection

    monkeypatch.setattr(db, "load_settings", lambda: settings)
    monkeypatch.setattr(db.psycopg, "connect", fake_connect)
    monkeypatch.setattr(db.time, "sleep", lambda _delay: None)

    assert db.get_connection() is connection
    assert len(calls) == 2


def test_get_connection_stops_after_three_transient_attempts(monkeypatch):
    settings = Settings(
        naver_client_id=None,
        naver_client_secret=None,
        collect_interval_seconds=600,
        log_level="INFO",
        postgres_host="localhost",
        postgres_port=5432,
        postgres_db="news",
        postgres_user="news",
        postgres_password="test-password",
    )
    calls = []

    def fail_connect(**_kwargs):
        calls.append(None)
        raise psycopg.OperationalError("connection unavailable")

    monkeypatch.setattr(db, "load_settings", lambda: settings)
    monkeypatch.setattr(db.psycopg, "connect", fail_connect)
    monkeypatch.setattr(db.time, "sleep", lambda _delay: None)

    with pytest.raises(psycopg.OperationalError):
        db.get_connection()
    assert len(calls) == 3


def test_save_logs_failure_when_database_and_failure_log_are_unavailable(monkeypatch, caplog):
    calls = []

    def fail_connection():
        calls.append(None)
        raise psycopg.OperationalError("database unavailable")

    now = datetime.now(timezone.utc)
    article = Article(
        url="https://example.invalid/news/1",
        source="naver_news",
        title="title",
        summary=None,
        publisher=None,
        published_at=now,
        collected_at=now,
        companies=[],
    )
    stats = CollectStats(
        source="naver_news",
        started_at=now,
        finished_at=now,
        fetched=1,
        valid=1,
        skipped=0,
    )
    monkeypatch.setattr(db, "get_connection", fail_connection)
    monkeypatch.setattr(db.time, "sleep", lambda _delay: None)

    result = save([article], stats)

    assert (result.inserted, result.updated, result.unchanged, result.failed) == (0, 0, 0, 1)
    assert len(calls) == 4  # three batch attempts, then one independent log attempt
    assert "batch save failed" in caplog.text
    assert "Could not write collect_log" in caplog.text


def _stats(**overrides) -> CollectStats:
    now = datetime.now(timezone.utc)
    fields = dict(source="naver_news", started_at=now, finished_at=now, fetched=1, valid=1, skipped=0)
    fields.update(overrides)
    return CollectStats(**fields)


@pytest.mark.parametrize(
    ("stats_overrides", "result", "expected"),
    [
        ({}, SaveResult(1, 0, 0, 0), "success"),
        ({}, SaveResult(0, 0, 1, 0), "success"),
        ({"skipped": 1}, SaveResult(1, 0, 0, 0), "partial"),
        ({"errors": ["x"]}, SaveResult(1, 0, 0, 0), "partial"),
        ({"errors": ["x"]}, SaveResult(0, 0, 0, 0), "failed"),
        ({}, SaveResult(0, 0, 0, 2), "failed"),
    ],
)
def test_run_status(stats_overrides, result, expected):
    assert _run_status(_stats(**stats_overrides), result) == expected


def test_permanent_error_is_not_retried(monkeypatch):
    calls = []

    def unique_violation():
        calls.append(None)
        raise psycopg.errors.UniqueViolation("duplicate")

    monkeypatch.setattr(db, "get_connection", unique_violation)
    now = datetime.now(timezone.utc)
    article = Article("https://example.invalid/2", "naver_news", "t", None, None, now, now, [])

    result = save([article], _stats())

    assert result.failed == 1
    assert len(calls) == 2  # batch 1회 (재시도 없음) + collect_log 1회
