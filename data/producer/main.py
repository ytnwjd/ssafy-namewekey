"""Producer 실행 진입점: 수집 -> 공통 JSON -> Kafka(news.raw).

기존 main.py(수집 -> DB 직접 저장)와 같은 반복 구조를 쓰되, 저장 대신 Kafka로 보낸다.
DB 저장은 Flink Job(consumer/)이 맡는다.

- 시작 시 Kafka 연결과 토픽 존재를 먼저 확인한다 (없으면 바로 종료 코드 1)
- 수집원마다 collect() -> serialize() -> send(), 수집원이 끝날 때마다 flush 후 요약 로그
  한 수집원이 실패해도 다음 수집원은 계속 진행한다
- COLLECT_INTERVAL_SECONDS(.env, 기본 600)마다 반복. --once면 한 번만 실행
- Ctrl+C: 진행 중인 수집원 전송을 마치고 종료. 한 번 더 누르면 즉시 중단
- --dry-run: Kafka에 보내지 않고 메시지를 표준 출력으로 내보낸다 (JSON Lines)

사용 예 (data/ 에서):
  python -m producer.main --once
  python -m producer.main --interval 600
  python -m producer.main --once --source rss_zdnet --dry-run
"""

import argparse
import logging
import os
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from collector.collect import collect
from common.config import load_settings
from common.logging_setup import setup_logging
from common.message import MessageSchemaError
from common.runtime import StopController
from common.sources import supported_sources
from producer.kafka_client import KafkaUnavailableError, NewsProducer
from producer.serializer import serialize

logger = logging.getLogger("producer")

_DATA_DIR = Path(__file__).resolve().parent.parent

Sender = Callable[[bytes, bytes], None]


@dataclass
class SourceSendResult:
    source: str
    collected: int = 0  # collect()가 돌려준 기사 수 (정제·중복 제거 후)
    sent: int = 0  # 전송 큐에 넣은 건수
    delivered: int = 0  # 브로커가 받았다고 확인한 건수
    failed: int = 0  # 전송 실패
    invalid: int = 0  # 계약을 어겨 보내지 않은 건수
    collect_errors: list[str] = field(default_factory=list)


def run_source(source: str, producer: NewsProducer | None, emit: Sender | None = None) -> SourceSendResult:
    """한 수집원을 수집해 전송한다. 예외를 밖으로 던지지 않는다.

    producer가 None이면 emit(key, value)로만 내보낸다 (--dry-run).
    """
    result = SourceSendResult(source)
    try:
        articles, stats = collect(source)
    except Exception as exc:  # 설정 파일 누락 등 수집 단계 전체 실패
        logger.exception("collect failed: source=%s", source)
        result.collect_errors.append(f"collect failed: {exc}")
        return result

    result.collect_errors = list(stats.errors)
    result.collected = len(articles)
    before = producer.stats.snapshot() if producer else None

    for article in articles:
        try:
            key, value = serialize(article)
        except MessageSchemaError as exc:
            result.invalid += 1
            logger.warning("skip article breaking message contract: url=%s (%s)", article.url, exc)
            continue
        if producer is not None:
            producer.send(key, value)
        if emit is not None:
            emit(key, value)

    if producer is None:
        result.sent = result.delivered = result.collected - result.invalid
        return result

    producer.flush()
    delta = producer.stats.since(before)
    result.sent, result.delivered, result.failed = delta.sent, delta.delivered, delta.failed
    return result


def run_once(
    sources: tuple[str, ...],
    producer: NewsProducer | None,
    stop: StopController | None = None,
    emit: Sender | None = None,
) -> list[SourceSendResult]:
    """모든 수집원을 한 번씩 실행한다. 정지 신호가 오면 남은 수집원은 건너뛴다."""
    results: list[SourceSendResult] = []
    for source in sources:
        if stop is not None and stop.stopped:
            logger.info("stop requested, skipping remaining sources from %s", source)
            break
        r = run_source(source, producer, emit)
        results.append(r)
        logger.info(
            "[%s] collected=%d | sent=%d delivered=%d failed=%d invalid=%d | collect_errors=%d",
            r.source,
            r.collected,
            r.sent,
            r.delivered,
            r.failed,
            r.invalid,
            len(r.collect_errors),
        )
    return results


def run_loop(
    sources: tuple[str, ...],
    producer: NewsProducer | None,
    interval_seconds: int,
    stop: StopController,
    once: bool = False,
    emit: Sender | None = None,
) -> int:
    """once면 한 번, 아니면 정지 신호가 올 때까지 interval마다 반복한다. 실행 횟수를 반환한다."""
    runs = 0
    while not stop.stopped:
        runs += 1
        logger.info("run #%d start: sources=%s", runs, ", ".join(sources))
        run_once(sources, producer, stop, emit)
        if once or stop.stopped:
            break
        logger.info("next run in %d seconds (Ctrl+C to stop)", interval_seconds)
        if stop.wait(interval_seconds):
            break
    logger.info("producer stopped after %d run(s)", runs)
    return runs


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="뉴스 수집 -> Kafka(news.raw) 전송 주기 실행")
    parser.add_argument("--once", action="store_true", help="한 번만 실행하고 종료")
    parser.add_argument("--interval", type=int, help="반복 주기(초). 기본은 COLLECT_INTERVAL_SECONDS")
    parser.add_argument(
        "--source",
        action="append",
        choices=supported_sources(),
        help="실행할 수집원 (여러 번 지정 가능). 기본은 전체",
    )
    parser.add_argument("--dry-run", action="store_true", help="Kafka에 보내지 않고 메시지를 표준 출력으로")
    args = parser.parse_args(argv)
    if args.interval is not None and args.interval <= 0:
        parser.error("--interval must be a positive number of seconds")
    return args


def _print_message(_key: bytes, value: bytes) -> None:
    sys.stdout.buffer.write(value + b"\n")
    sys.stdout.flush()


def main(argv: list[str] | None = None) -> int:
    # config/, logs/ 등 상대 경로를 data/ 기준으로 맞춘다
    os.chdir(_DATA_DIR)
    args = parse_args(argv)
    settings = load_settings()
    setup_logging(settings.log_level)

    sources = tuple(args.source) if args.source else supported_sources()
    interval = args.interval or settings.collect_interval_seconds

    producer: NewsProducer | None = None
    emit: Sender | None = None
    if args.dry_run:
        emit = _print_message
        logger.info("dry run: messages are printed, not sent")
    else:
        producer = NewsProducer(settings.kafka_bootstrap_servers, settings.kafka_topic_news)
        try:
            producer.ensure_topic()
        except KafkaUnavailableError as exc:
            logger.error("%s", exc)
            return 1
        logger.info("sending to %s @ %s", settings.kafka_topic_news, settings.kafka_bootstrap_servers)

    stop = StopController()
    stop.install()
    try:
        run_loop(sources, producer, interval, stop, once=args.once, emit=emit)
    except KeyboardInterrupt:
        logger.warning("aborted")
        if producer is not None:
            producer.flush(5)
        return 130
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
