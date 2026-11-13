"""검증용 테스트 메시지 전송.

정상 메시지, 같은 기사 반복, 내용이 바뀐 같은 URL, 요약 없는 기사, 깨진 JSON, 필수 필드 누락,
시각 형식 오류, article_id 불일치 메시지를 news.raw에 보내 Flink의
DLQ 분리·중복 방지·갱신 처리를 확인한다.

- URL은 https://pipeline-test.invalid/... 고정 → 여러 번 실행해도 같은 기사로 취급된다
  (실행할 때마다 다른 기사로 만들려면 --run-id 사용)
- 보내기 전에 common.message.parse_message로 각 메시지의 예상 결과(정상/parse/schema)를
  직접 확인해 표로 출력한다

사용 예 (data/ 에서):
  python -m scripts.send_test_messages            # 보내기
  python -m scripts.send_test_messages --dry-run  # 보내지 않고 표만 확인
  python -m scripts.send_test_messages --run-id 2
"""

import argparse
import json
import sys
from dataclasses import dataclass
from datetime import datetime, timezone

from common import message
from common.config import load_settings
from common.models import Article

BASE_URL = "https://pipeline-test.invalid"


@dataclass
class TestCase:
    name: str
    key: bytes | None
    value: bytes
    expected: str  # 정상 / parse / schema
    flink_result: str  # Flink·DB에서 기대하는 동작


def _article(path: str, **overrides) -> Article:
    now = datetime.now(timezone.utc)
    fields = dict(
        url=f"{BASE_URL}/{path}",
        source="naver_news",
        title="[파이프라인 테스트] 삼성전자, AI 반도체 투자 확대",
        summary="삼성전자가 AI 반도체 생산 설비 투자를 늘린다고 밝혔다.",
        publisher="테스트신문",
        published_at=now,
        collected_at=now,
        companies=["삼성전자"],
    )
    fields.update(overrides)
    return Article(**fields)


def _raw(payload: dict) -> bytes:
    return message.dumps(payload)


def build_cases(run_id: str = "") -> list[TestCase]:
    suffix = f"-{run_id}" if run_id else ""
    base = message.to_message(_article(f"news/1{suffix}"))
    changed = message.to_message(_article(f"news/1{suffix}", title="[파이프라인 테스트] 삼성전자, AI 반도체 투자 2배로 확대"))
    no_summary = message.to_message(_article(f"news/2{suffix}", summary=None, publisher=None))

    missing_title = dict(base)
    del missing_title["title"]
    bad_time = dict(base, published_at="2026-11-13 10:26:48")
    wrong_id = dict(base, article_id="0" * 64)
    key = base["article_id"].encode()

    return [
        TestCase("정상 기사", key, _raw(base), "정상", "신규 저장 (inserted)"),
        TestCase("같은 기사 반복", key, _raw(base), "정상", "건너뜀 또는 unchanged (행 수 그대로)"),
        TestCase("같은 URL, 제목 변경", key, _raw(changed), "정상", "갱신 (updated, updated_at 기록, 재임베딩)"),
        TestCase(
            "요약 없는 기사",
            no_summary["article_id"].encode(),
            _raw(no_summary),
            "정상",
            "신규 저장, summary NULL, 제목만 임베딩",
        ),
        TestCase("깨진 JSON", b"broken-json", b'{"title": "broken', "parse", "news.dlq (error_type=parse)"),
        TestCase("필수 필드 누락 (title)", key, _raw(missing_title), "schema", "news.dlq (error_type=schema)"),
        TestCase("시각 형식 오류", key, _raw(bad_time), "schema", "news.dlq (error_type=schema)"),
        TestCase("article_id 불일치", key, _raw(wrong_id), "schema", "news.dlq (error_type=schema)"),
    ]


def check_locally(case: TestCase) -> str:
    """parse_message로 실제 분류 결과를 구한다 (Flink와 같은 함수)."""
    try:
        message.parse_message(case.value)
    except message.MessageError as exc:
        return exc.error_type
    return "정상"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="news.raw 검증용 테스트 메시지 전송")
    parser.add_argument("--dry-run", action="store_true", help="보내지 않고 예상 결과 표만 출력")
    parser.add_argument("--run-id", default="", help="URL에 붙일 구분자 (실행마다 다른 기사로 만들 때)")
    args = parser.parse_args(argv)

    cases = build_cases(args.run_id)
    mismatches = 0
    print(f"{'#':>2}  {'케이스':<22} {'검증 결과':<8} Flink·DB 기대 동작")
    for i, case in enumerate(cases, 1):
        actual = check_locally(case)
        mark = "" if actual == case.expected else f"  ← 예상({case.expected})과 다름"
        mismatches += actual != case.expected
        print(f"{i:>2}  {case.name:<22} {actual:<8} {case.flink_result}{mark}")
    if mismatches:
        print(f"\n{mismatches} case(s) do not match the expected classification", file=sys.stderr)
        return 1
    if args.dry_run:
        return 0

    from producer.kafka_client import KafkaUnavailableError, NewsProducer

    settings = load_settings()
    producer = NewsProducer(settings.kafka_bootstrap_servers, settings.kafka_topic_news)
    try:
        producer.ensure_topic()
    except KafkaUnavailableError as exc:
        print(exc, file=sys.stderr)
        return 1
    for case in cases:
        producer.send(case.key or b"", case.value)
    producer.flush()
    print(
        f"\nsent to {settings.kafka_topic_news}: delivered={producer.stats.delivered} "
        f"failed={producer.stats.failed}"
    )
    print(json.dumps({"base_article_id": cases[0].key.decode()}, ensure_ascii=False))
    return 0 if producer.stats.failed == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
