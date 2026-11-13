"""main.py 주기 실행 테스트. collect/save/seed는 모두 가짜로 바꾼다."""

from datetime import datetime, timezone

import pytest

import main
from common.models import Article, CollectStats, SaveResult


def _stats(source: str, **overrides) -> CollectStats:
    now = datetime.now(timezone.utc)
    fields = dict(source=source, started_at=now, finished_at=now, fetched=1, valid=1, skipped=0)
    fields.update(overrides)
    return CollectStats(**fields)


def _article(source: str) -> Article:
    now = datetime.now(timezone.utc)
    return Article(f"https://example.invalid/{source}", source, "t", None, None, now, now, [])


@pytest.fixture
def fake_pipeline(monkeypatch):
    """collect/save 호출을 기록한다. failing 집합에 넣은 수집원은 collect에서 예외가 난다."""
    calls = {"collect": [], "save": [], "failing": set()}

    def fake_collect(source):
        calls["collect"].append(source)
        if source in calls["failing"]:
            raise FileNotFoundError("config/companies.yaml")
        return [_article(source)], _stats(source)

    def fake_save(articles, stats):
        calls["save"].append((articles, stats))
        return SaveResult(len(articles), 0, 0, 0)

    monkeypatch.setattr(main, "collect", fake_collect)
    monkeypatch.setattr(main, "save", fake_save)
    return calls


# ── run_once ───────────────────────────────────────────────


def test_run_once_collects_and_saves_every_source(fake_pipeline):
    results = main.run_once(("a", "b"))

    assert fake_pipeline["collect"] == ["a", "b"]
    assert [r.source for r in results] == ["a", "b"]
    assert all(r.result.inserted == 1 for r in results)


def test_collect_failure_is_logged_to_collect_log_and_next_source_continues(fake_pipeline):
    fake_pipeline["failing"].add("a")

    results = main.run_once(("a", "b"))

    assert fake_pipeline["collect"] == ["a", "b"]
    failed_articles, failed_stats = fake_pipeline["save"][0]
    assert failed_articles == []  # 실패 기록만 남기도록 빈 배치로 save 호출
    assert failed_stats.source == "a"
    assert "collect failed" in failed_stats.errors[0]
    assert results[1].result.inserted == 1


def test_run_once_skips_remaining_sources_after_stop(fake_pipeline):
    stop = main.StopController()
    stop.event.set()

    results = main.run_once(("a", "b"), stop)

    assert results == []
    assert fake_pipeline["collect"] == []


# ── run_loop ───────────────────────────────────────────────


def test_run_loop_once_runs_single_time(fake_pipeline):
    runs = main.run_loop(("a",), interval_seconds=600, stop=main.StopController(), once=True)

    assert runs == 1
    assert fake_pipeline["collect"] == ["a"]


def test_run_loop_repeats_until_stopped(fake_pipeline, monkeypatch):
    stop = main.StopController()
    waits = []

    def fake_wait(seconds):
        waits.append(seconds)
        if len(waits) == 2:  # 두 번째 대기 중 Ctrl+C
            stop.event.set()
            return True
        return False

    monkeypatch.setattr(stop, "wait", fake_wait)

    runs = main.run_loop(("a",), interval_seconds=30, stop=stop)

    assert runs == 2
    assert waits == [30, 30]
    assert fake_pipeline["collect"] == ["a", "a"]


def test_stop_during_run_finishes_current_source_then_exits(monkeypatch):
    stop = main.StopController()
    collected = []

    def collect_and_receive_signal(source):
        collected.append(source)
        stop.handle(2, None)  # 첫 번째 수집원 처리 중 Ctrl+C
        return [], _stats(source)

    monkeypatch.setattr(main, "collect", collect_and_receive_signal)
    monkeypatch.setattr(main, "save", lambda articles, stats: SaveResult(0, 0, 0, 0))

    runs = main.run_loop(("a", "b"), interval_seconds=600, stop=stop)

    assert runs == 1
    assert collected == ["a"]  # 진행 중이던 a는 끝내고 b는 시작하지 않음


# ── StopController ─────────────────────────────────────────


def test_second_signal_aborts_immediately():
    stop = main.StopController()
    stop.handle(2, None)

    assert stop.stopped
    with pytest.raises(KeyboardInterrupt):
        stop.handle(2, None)


def test_wait_returns_early_when_stopped():
    stop = main.StopController()
    stop.event.set()
    assert stop.wait(600) is True


def test_wait_returns_false_after_timeout():
    assert main.StopController().wait(0.05) is False


# ── seed / main ────────────────────────────────────────────


def test_seed_failure_does_not_stop_collector(monkeypatch, caplog):
    def broken_seed():
        raise ConnectionError("db down")

    monkeypatch.setattr(main.seed_module, "seed", broken_seed)

    main.run_seed()

    assert "seed failed" in caplog.text


@pytest.fixture
def isolated_main(monkeypatch):
    """main()이 실제 신호 핸들러·로깅·작업 디렉터리를 바꾸지 않게 하고 호출 인자를 기록한다."""
    recorded = {"seed": 0}
    monkeypatch.setattr(main.os, "chdir", lambda _path: None)
    monkeypatch.setattr(main, "setup_logging", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(main.StopController, "install", lambda self: None)
    monkeypatch.setattr(main, "run_seed", lambda: recorded.__setitem__("seed", recorded["seed"] + 1))

    def fake_run_loop(sources, interval_seconds, stop, once=False):
        recorded.update(sources=sources, interval=interval_seconds, once=once)
        return 1

    monkeypatch.setattr(main, "run_loop", fake_run_loop)
    return recorded


def test_main_defaults_use_all_sources_and_env_interval(isolated_main, monkeypatch):
    monkeypatch.setenv("COLLECT_INTERVAL_SECONDS", "123")

    assert main.main([]) == 0
    assert isolated_main["sources"] == main.supported_sources()
    assert isolated_main["interval"] == 123
    assert isolated_main["once"] is False
    assert isolated_main["seed"] == 1


def test_main_options_override_defaults(isolated_main):
    assert main.main(["--once", "--interval", "5", "--source", "naver_news", "--no-seed"]) == 0
    assert isolated_main["sources"] == ("naver_news",)
    assert isolated_main["interval"] == 5
    assert isolated_main["once"] is True
    assert isolated_main["seed"] == 0


def test_main_rejects_non_positive_interval():
    with pytest.raises(SystemExit):
        main.parse_args(["--interval", "0"])
