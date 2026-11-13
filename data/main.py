"""collect -> save 주기 실행 진입점.

- 시작 시 storage.seed로 수집원·기업 사전 데이터를 맞춘다 (--no-seed로 생략)
- 수집원마다 collector.collect.collect() -> storage.repository.save()
  한 수집원이 실패해도 다음 수집원은 계속 진행하고, 실패도 collect_log에 남긴다
- COLLECT_INTERVAL_SECONDS(.env, 기본 600)마다 반복. --once면 한 번만 실행
- Ctrl+C(SIGINT)/SIGTERM: 진행 중인 수집원 처리를 마치고 정상 종료. 한 번 더 누르면 즉시 중단
- 실행마다 수집원별 요약(가져온 수/유효/신규/갱신/변경 없음/실패) 로그 출력

사용:
  python main.py --once
  python main.py                 # COLLECT_INTERVAL_SECONDS 주기로 반복
  python main.py --interval 60   # 주기 덮어쓰기
"""

import argparse
import logging
import os
import signal
import threading
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from collector.collect import collect
from common.config import load_settings
from common.logging_setup import setup_logging
from common.models import CollectStats, SaveResult
from common.sources import supported_sources
from storage import seed as seed_module
from storage.repository import save

logger = logging.getLogger("main")

_DATA_DIR = Path(__file__).resolve().parent


@dataclass
class SourceRunResult:
    source: str
    stats: CollectStats
    result: SaveResult


class StopController:
    """첫 신호는 '이번 수집원 처리 후 종료', 두 번째 신호는 즉시 중단(KeyboardInterrupt)."""

    def __init__(self) -> None:
        self.event = threading.Event()

    def handle(self, signum, _frame) -> None:
        if self.event.is_set():
            logger.warning("second stop signal received, aborting now")
            raise KeyboardInterrupt
        logger.info("stop signal (%s) received, finishing current work before exit", signum)
        self.event.set()

    def install(self) -> None:
        signal.signal(signal.SIGINT, self.handle)
        if hasattr(signal, "SIGTERM"):
            signal.signal(signal.SIGTERM, self.handle)

    @property
    def stopped(self) -> bool:
        return self.event.is_set()

    def wait(self, seconds: float) -> bool:
        """seconds 동안 대기. 중간에 정지 신호가 오면 True를 반환한다.

        Windows에서도 Ctrl+C에 바로 반응하도록 1초 단위로 나눠 기다린다.
        """
        deadline = time.monotonic() + seconds
        while (remaining := deadline - time.monotonic()) > 0:
            if self.event.wait(min(1.0, remaining)):
                return True
        return self.event.is_set()


def run_source(source: str) -> SourceRunResult:
    """한 수집원을 수집·저장한다. 예외를 밖으로 던지지 않는다."""
    try:
        articles, stats = collect(source)
    except Exception as exc:  # 설정 파일 누락 등 수집 단계 전체 실패
        logger.exception("collect failed: source=%s", source)
        now = datetime.now(timezone.utc)
        articles = []
        stats = CollectStats(
            source=source,
            started_at=now,
            finished_at=now,
            fetched=0,
            valid=0,
            skipped=0,
            errors=[f"collect failed: {exc}"],
        )

    result = save(articles, stats)  # 내부에서 DB 오류를 처리하고 collect_log를 남긴다
    return SourceRunResult(source, stats, result)


def run_once(sources: tuple[str, ...], stop: StopController | None = None) -> list[SourceRunResult]:
    """모든 수집원을 한 번씩 실행한다. 정지 신호가 오면 남은 수집원은 건너뛴다."""
    results: list[SourceRunResult] = []
    for source in sources:
        if stop is not None and stop.stopped:
            logger.info("stop requested, skipping remaining sources from %s", source)
            break
        run = run_source(source)
        results.append(run)
        logger.info(
            "[%s] fetched=%d valid=%d skipped=%d | inserted=%d updated=%d unchanged=%d failed=%d"
            " | collect_errors=%d",
            run.source,
            run.stats.fetched,
            run.stats.valid,
            run.stats.skipped,
            run.result.inserted,
            run.result.updated,
            run.result.unchanged,
            run.result.failed,
            len(run.stats.errors),
        )
    return results


def run_seed() -> None:
    """사전 데이터 동기화. 실패해도 수집은 계속한다 (저장 단계에서 다시 오류가 기록됨)."""
    try:
        seed_module.seed()
    except Exception:
        logger.exception("seed failed, continuing without it")


def run_loop(
    sources: tuple[str, ...],
    interval_seconds: int,
    stop: StopController,
    once: bool = False,
) -> int:
    """once면 한 번, 아니면 정지 신호가 올 때까지 interval마다 반복한다. 실행 횟수를 반환한다."""
    runs = 0
    while not stop.stopped:
        runs += 1
        logger.info("run #%d start: sources=%s", runs, ", ".join(sources))
        run_once(sources, stop)
        if once or stop.stopped:
            break
        logger.info("next run in %d seconds (Ctrl+C to stop)", interval_seconds)
        if stop.wait(interval_seconds):
            break
    logger.info("collector stopped after %d run(s)", runs)
    return runs


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="뉴스 수집 -> PostgreSQL 저장 주기 실행")
    parser.add_argument("--once", action="store_true", help="한 번만 실행하고 종료")
    parser.add_argument("--interval", type=int, help="반복 주기(초). 기본은 COLLECT_INTERVAL_SECONDS")
    parser.add_argument(
        "--source",
        action="append",
        choices=supported_sources(),
        help="실행할 수집원 (여러 번 지정 가능). 기본은 전체",
    )
    parser.add_argument("--no-seed", action="store_true", help="시작 시 사전 데이터 동기화 생략")
    args = parser.parse_args(argv)
    if args.interval is not None and args.interval <= 0:
        parser.error("--interval must be a positive number of seconds")
    return args


def main(argv: list[str] | None = None) -> int:
    # config/companies.yaml, logs/ 등 상대 경로를 data/ 기준으로 맞춘다
    os.chdir(_DATA_DIR)
    args = parse_args(argv)
    settings = load_settings()
    setup_logging(settings.log_level)

    sources = tuple(args.source) if args.source else supported_sources()
    interval = args.interval or settings.collect_interval_seconds

    stop = StopController()
    stop.install()

    try:
        if not args.no_seed:
            run_seed()
        run_loop(sources, interval, stop, once=args.once)
    except KeyboardInterrupt:
        logger.warning("aborted")
        return 130
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
