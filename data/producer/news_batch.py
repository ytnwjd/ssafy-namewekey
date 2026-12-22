"""뉴스 수집 한 번 (Airflow news_collect DAG가 부른다): 수집 -> HDFS 원본 -> Kafka(news.raw).

- 수집원마다 collector.collect()를 한 번만 부르고, 같은 메시지를 두 곳에 쓴다.
  - HDFS: {RAW_NEWS_ROOT}/dt=YYYY-MM-DD/news_HHMMSS.jsonl (날짜 · 시각은 실행 기준 시각, 한국 시간)
    한 줄에 news.raw 메시지 하나 (docs/stream-contract.md).
  - Kafka: news.raw. DB 저장은 Flink Job(consumer/)이 맡는다.
- 같은 실행을 다시 돌리면 (Airflow 재시도) 수집하지 않고, 이미 저장한 HDFS 원본을 읽어 그대로 다시 보낸다.
  그래서 한 실행에서 Kafka로 나간 메시지는 항상 HDFS 원본과 같다.
- 원본은 같은 폴더의 임시 파일(.news_HHMMSS.jsonl.tmp-*)에 다 쓴 뒤 최종 경로로 rename한다.
  업로드가 중간에 끊겨 잘린 파일이 남아도 임시 경로에만 남으므로, 재시도가 불완전한 원본을
  완성본으로 알고 재사용하지 않는다. rename은 NameNode에서 이름만 바뀌어 한 번에 일어난다.
- 전송은 at-least-once다. 재시도하면 이미 전달된 메시지도 다시 보낸다.
  key가 article_id이고 Flink Sink가 URL 기준 upsert · 기업 연결 ON CONFLICT DO NOTHING이라 DB에 중복이 생기지 않는다.
- Kafka 연결을 먼저 확인한다. 브로커가 없으면 수집(네이버 호출)도 하지 않고 실패한다.
- 실패로 보는 것 (Airflow가 재시도): Kafka 연결 실패, 모든 수집원 실패, HDFS 저장 실패, 전송 실패.
  수집원 일부만 실패하면 나머지는 저장 · 전송하고 결과에 오류를 남긴다.

사용 예 (data/ 에서, HDFS · Kafka가 떠 있을 때):
  python -m producer.news_batch
"""

import json
import logging
import os
import sys
import uuid
from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

from collector.collect import collect
from common.config import load_settings
from common.message import MessageError, MessageSchemaError, parse_message
from common.sources import supported_sources
from producer.kafka_client import NewsProducer
from producer.serializer import serialize

logger = logging.getLogger("producer.news_batch")

KST = ZoneInfo("Asia/Seoul")
DEFAULT_RAW_NEWS_ROOT = "/raw/news"

Writer = Callable[[str, str], object]
Reader = Callable[[str], str | None]  # 파일이 없으면 None
Renamer = Callable[[str, str], bool]  # 대상이 이미 있으면 False
Deleter = Callable[[str], object]


@dataclass
class SourceBatchResult:
    source: str
    collected: int = 0  # collect()가 돌려준 기사 수 (정제 · 중복 제거 후)
    invalid: int = 0  # 메시지 계약을 어겨 뺀 건수
    errors: list[str] = field(default_factory=list)


@dataclass
class NewsBatchResult:
    run_at: str
    hdfs_path: str | None = None  # 보낼 기사가 없으면 None
    reused_raw: bool = False  # 재시도라서 수집하지 않고 기존 HDFS 원본을 다시 보냈는지
    messages: int = 0
    sent: int = 0
    delivered: int = 0
    failed: int = 0
    sources: list[SourceBatchResult] = field(default_factory=list)


def raw_news_path(run_at: datetime, root: str | None = None) -> str:
    """실행 시각(한국 시간 기준)으로 HDFS 원본 파일 경로를 만든다."""
    root = (root or os.getenv("RAW_NEWS_ROOT") or DEFAULT_RAW_NEWS_ROOT).rstrip("/")
    local = run_at.astimezone(KST)
    return f"{root}/dt={local:%Y-%m-%d}/news_{local:%H%M%S}.jsonl"


def temp_raw_path(path: str) -> str:
    """같은 폴더의 임시 경로. 점으로 시작해 Spark · Hive가 읽지 않는다."""
    folder, name = path.rsplit("/", 1)
    return f"{folder}/.{name}.tmp-{uuid.uuid4().hex[:12]}"


def store_raw(path: str, content: str, *, write: Writer, rename: Renamer, delete: Deleter) -> None:
    """임시 경로에 다 쓴 뒤 path로 rename한다. 실패하면 임시 파일을 지우고 예외를 그대로 낸다.

    path에 이미 파일이 있으면 (겹쳐 돈 실행) 덮어쓰지 않고 실패한다. 다음 재시도가 그 파일을 재사용한다.
    """
    temp = temp_raw_path(path)
    try:
        write(temp, content)
        if not rename(temp, path):
            raise RuntimeError(f"raw file already exists, not overwritten: {path}")
    except Exception:
        try:
            delete(temp)
        except Exception:  # 지우지 못해도 임시 파일은 재시도에서 읽지 않는다
            logger.warning("could not delete temp raw file: %s", temp, exc_info=True)
        raise


def collect_messages(sources: tuple[str, ...]) -> tuple[list[tuple[bytes, bytes]], list[SourceBatchResult]]:
    """수집원마다 수집해 news.raw 메시지 (key, value)로 바꾼다. 수집원 하나가 실패해도 계속한다."""
    messages: list[tuple[bytes, bytes]] = []
    results: list[SourceBatchResult] = []
    for source in sources:
        result = SourceBatchResult(source)
        results.append(result)
        try:
            articles, stats = collect(source)
        except Exception as exc:  # 설정 파일 누락 등 수집원 전체 실패
            logger.exception("collect failed: source=%s", source)
            result.errors.append(f"collect failed: {exc}")
            continue

        result.errors.extend(stats.errors)
        result.collected = len(articles)
        for article in articles:
            try:
                messages.append(serialize(article))
            except MessageSchemaError as exc:
                result.invalid += 1
                logger.warning("skip article breaking message contract: url=%s (%s)", article.url, exc)
        logger.info(
            "[%s] collected=%d invalid=%d errors=%d",
            source,
            result.collected,
            result.invalid,
            len(result.errors),
        )
    return messages, results


def messages_from_raw(content: str, path: str) -> list[tuple[bytes, bytes]]:
    """저장해 둔 HDFS 원본을 news.raw 메시지 (key, value)로 되돌린다. value는 파일의 줄 그대로다."""
    messages: list[tuple[bytes, bytes]] = []
    for number, line in enumerate(content.splitlines(), start=1):
        if not line:
            continue
        try:
            article_id = parse_message(line)["article_id"]
        except MessageError as exc:
            # 원본이 깨졌으면 다시 수집해 덮어쓰지 않고 멈춘다 (이미 보낸 메시지와 달라질 수 있다)
            raise RuntimeError(f"raw file has an invalid message at line {number}: {path} ({exc})") from exc
        messages.append((article_id.encode("utf-8"), line.encode("utf-8")))
    return messages


def run_news_batch(
    run_at: datetime | None = None,
    *,
    sources: tuple[str, ...] | None = None,
    producer: NewsProducer | None = None,
    write: Writer | None = None,
    read: Reader | None = None,
    rename: Renamer | None = None,
    delete: Deleter | None = None,
) -> NewsBatchResult:
    """한 번 수집해 HDFS에 원본을 남기고 Kafka로 보낸다. 실패하면 RuntimeError 계열을 던진다.

    같은 실행 시각의 원본이 이미 있으면 (재시도) 수집하지 않고 그 원본을 그대로 다시 보낸다.
    """
    run_at = run_at or datetime.now(timezone.utc)
    settings = load_settings()
    sources = sources or supported_sources()

    if producer is None:
        producer = NewsProducer(settings.kafka_bootstrap_servers, settings.kafka_topic_news)
    producer.ensure_topic()  # 브로커가 없으면 수집 전에 실패 (KafkaUnavailableError)

    if None in (write, read, rename, delete):
        from storage import hdfs  # 테스트 · dry 실행에서는 불러오지 않는다

        write = write or hdfs.write_file
        read = read or hdfs.read_file
        rename = rename or hdfs.rename_file
        delete = delete or hdfs.delete_file

    result = NewsBatchResult(run_at=run_at.isoformat())
    path = raw_news_path(run_at)
    existing = read(path)

    if existing is not None:
        messages = messages_from_raw(existing, path)
        result.reused_raw = True
        result.hdfs_path = path
        result.messages = len(messages)
        logger.info("raw file already exists, resending it without collecting: %s (%d)", path, len(messages))
    else:
        messages, result.sources = collect_messages(sources)
        result.messages = len(messages)

        if all(r.errors and not r.collected for r in result.sources):
            raise RuntimeError(f"every source failed: {[asdict(r) for r in result.sources]}")

        if not messages:
            logger.info("no articles to store or send")
            return result

        lines = "".join(value.decode("utf-8") + "\n" for _, value in messages)
        store_raw(path, lines, write=write, rename=rename, delete=delete)
        result.hdfs_path = path
        logger.info("stored %d raw articles: %s", len(messages), path)

    before = producer.stats.snapshot()
    for key, value in messages:
        producer.send(key, value)
    producer.flush()
    delta = producer.stats.since(before)
    result.sent, result.delivered, result.failed = delta.sent, delta.delivered, delta.failed
    logger.info(
        "sent to %s: sent=%d delivered=%d failed=%d",
        producer.topic,
        result.sent,
        result.delivered,
        result.failed,
    )

    if result.failed:
        raise RuntimeError(f"{result.failed} message(s) failed to reach Kafka (raw kept at {path})")
    return result


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")
    result = run_news_batch()
    print(json.dumps(asdict(result), ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
