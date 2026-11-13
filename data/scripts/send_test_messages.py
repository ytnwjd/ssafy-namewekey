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
from dataclasses import dataclass, replace
from datetime import datetime, timedelta, timezone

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


def build_b02_smoke_cases(run_id: str = "") -> list[TestCase]:
    """B-02 happy/invalid ordering: malformed JSON, schema error, valid article."""
    marker = f"b02-smoke-{run_id or 'default'}"
    article = message.to_message(_article(f"b02-smoke/{run_id or 'default'}"))
    missing_title = dict(article)
    del missing_title["title"]
    missing_title["run_id"] = marker
    return [
        TestCase(
            "깨진 JSON",
            None,
            f'{{"run_id":"{marker}","title":'.encode("utf-8"),
            "parse",
            "news.dlq (error_type=parse)",
        ),
        TestCase(
            "구조 오류 JSON",
            None,
            _raw(missing_title),
            "schema",
            "news.dlq (error_type=schema)",
        ),
        TestCase(
            "정상 기사",
            article["article_id"].encode("ascii"),
            _raw(article),
            "정상",
            "validated news stream (article_id 확인)",
        ),
    ]


def build_b03_state_cases(run_id: str = "") -> list[TestCase]:
    """Send one URL through the B-03 state transitions in order."""
    article = _article(f"b03-state/{run_id or 'default'}", summary=None)
    collected_later = replace(article, collected_at=article.collected_at + timedelta(minutes=5))
    revised = replace(
        article,
        title="[파이프라인 테스트] 삼성전자 AI 기술 공개 및 투자 확대",
        summary="삼성전자가 신규 투자를 발표했다.",
        collected_at=article.collected_at + timedelta(minutes=10),
    )
    with_company = replace(revised, companies=["삼성전자", "카카오"])
    versions = [article, article, collected_later, revised, with_company]
    expected = ["created", "unchanged", "unchanged", "content_updated", "companies_added"]
    names = ["최초", "동일 내용", "수집 시각만 변경", "제목·요약 변경", "새 기업 연결"]
    cases = []
    for name, version, change_type in zip(names, versions, expected):
        payload = message.to_message(version)
        cases.append(
            TestCase(
                name,
                payload["article_id"].encode("ascii"),
                _raw(payload),
                "정상",
                f"change_type={change_type}",
            )
        )
    return cases


def build_b06_cases(run_id: str, phase: str) -> list[TestCase]:
    """Build deterministic integration phases; reuse one article URL across phases."""
    if not run_id:
        raise ValueError("--b06-phase requires a unique --run-id")
    path = f"b06/{run_id}/state"
    base_article = _article(
        path,
        title=f"[B06 {run_id}] Samsung AI article",
        summary=f"[B06 {run_id}] initial content",
        companies=["삼성전자"],
    )
    base = message.to_message(base_article)
    if phase == "baseline":
        malformed = f'{{"run_id":"b06-{run_id}","title":'.encode("utf-8")
        schema_error = dict(base)
        del schema_error["title"]
        article_id = base["article_id"].encode("ascii")
        return [
            TestCase("B06 malformed JSON", None, malformed, "parse", "news.dlq"),
            TestCase("B06 schema error", None, _raw(schema_error), "schema", "news.dlq"),
            TestCase("B06 initial article", article_id, _raw(base), "정상", "PostgreSQL insert"),
            TestCase("B06 duplicate article", article_id, _raw(base), "정상", "unchanged/no duplicate"),
        ]
    if phase == "company-add":
        with_company = replace(base_article, companies=["삼성전자", "카카오"])
        payload = message.to_message(with_company)
        return [TestCase("B06 company addition", payload["article_id"].encode("ascii"), _raw(payload), "정상", "new company link; embedding preserved")]
    if phase == "similarity-candidates":
        cases = []
        for index in range(1, 7):
            candidate = _article(
                f"b06/{run_id}/similarity/{index}",
                title=f"[B06 {run_id}] similarity candidate {index}",
                summary=f"Distinct test content for nearest-neighbor rank {index}",
                companies=["삼성전자"],
            )
            payload = message.to_message(candidate)
            cases.append(
                TestCase(
                    f"B06 similarity candidate {index}",
                    payload["article_id"].encode("ascii"),
                    _raw(payload),
                    "정상",
                    "vector candidate",
                )
            )
        return cases
    if phase == "content-update":
        revised = replace(
            base_article,
            title=f"[B06 {run_id}] Samsung AI article revised",
            summary=f"[B06 {run_id}] changed content",
        )
        payload = message.to_message(revised)
        return [TestCase("B06 content update", payload["article_id"].encode("ascii"), _raw(payload), "정상", "update; embedding follows GMS result")]
    if phase == "db-recovery":
        recovery_article = _article(
            f"b06/{run_id}/db-recovery",
            title=f"[B06 {run_id}] DB recovery article",
            summary=f"[B06 {run_id}] transient sink failure",
            companies=["삼성전자"],
        )
        payload = message.to_message(recovery_article)
        return [TestCase("B06 DB recovery", payload["article_id"].encode("ascii"), _raw(payload), "정상", "retry after PostgreSQL is restored")]
    raise ValueError(f"unknown B06 phase: {phase}")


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
    parser.add_argument(
        "--b02-smoke",
        action="store_true",
        help="깨진 JSON → 계약 오류 JSON → 정상 기사 세 건만 전송",
    )
    parser.add_argument(
        "--b03-state-smoke",
        action="store_true",
        help="한 URL의 최초·반복·수집시각·내용·기업 변경 다섯 건을 순서대로 전송",
    )
    parser.add_argument(
        "--b06-phase",
        choices=("baseline", "company-add", "similarity-candidates", "content-update", "db-recovery"),
        help="send one phase of the B-06 integration scenario",
    )
    args = parser.parse_args(argv)

    if sum((args.b02_smoke, args.b03_state_smoke, args.b06_phase is not None)) > 1:
        parser.error("--b02-smoke, --b03-state-smoke, and --b06-phase cannot be combined")
    if args.b06_phase:
        try:
            cases = build_b06_cases(args.run_id, args.b06_phase)
        except ValueError as exc:
            parser.error(str(exc))
    elif args.b02_smoke:
        cases = build_b02_smoke_cases(args.run_id)
    elif args.b03_state_smoke:
        cases = build_b03_state_cases(args.run_id)
    else:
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
    first_article_id = next((case.key.decode("ascii") for case in cases if case.key), None)
    print(json.dumps({"first_article_id": first_article_id}, ensure_ascii=False))
    return 0 if producer.stats.failed == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
