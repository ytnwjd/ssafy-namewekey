"""수집 진입점.

collect(source_name) -> tuple[list[Article], CollectStats]
  1. sources/{source_name}에서 원본 데이터 fetch
  2. clean.py로 정제 (strip_html, parse_datetime, normalize_url)
  3. clean.validate로 검증, 실패 항목은 skipped로 집계하고 계속 진행
  4. company_matcher로 companies 채우기
  5. Article 리스트 + CollectStats 반환

오류 처리 정책 (F605, 수집 쪽):
- HTTP 요청 timeout=10초, 실패 시 지수 백오프로 최대 3회 재시도
- 그래도 실패하면 해당 기업/수집원만 건너뛰고 CollectStats.errors에 기록
- 항목 단위 실패(필수 값 없음, 날짜 파싱 실패 등)는 skipped로 세고 계속 진행
- 한 수집원의 실패가 다른 수집원 수집을 멈추지 않아야 함
- 모든 단계는 logging으로 남김

CLI:
  python -m collector.collect --source naver_news --dry-run
    -> output/{source}_{timestamp}.json 에 결과 저장, 통계를 콘솔에 출력
"""

from common.models import Article, CollectStats  # noqa: F401


def collect(source_name: str) -> tuple[list[Article], CollectStats]:
    raise NotImplementedError


def _main() -> None:
    """TODO: argparse로 --source, --dry-run 처리."""
    raise NotImplementedError


if __name__ == "__main__":
    _main()
