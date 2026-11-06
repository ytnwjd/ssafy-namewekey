"""저장 진입점.

save(articles, stats) -> SaveResult
  1. content_hash = hash(title + summary) 계산
  2. INSERT ... ON CONFLICT (url) DO UPDATE ...
     WHERE content_hash가 다를 때만 갱신(updated_at = now())
     -> inserted / updated / unchanged 를 psycopg의 반환 행(xmax, RETURNING 등)으로 구분
  3. 같은 URL이 다른 수집원에서 들어와도 기존 source_id를 유지 (최초 수집원 보존)
  4. article_company 매핑 저장. company 테이블에 없는 기업명은 건너뛰고 로그만 남김
  5. 배치 단위 트랜잭션 — 배치 실패 시 롤백 + failed 집계, 다음 배치는 계속 진행
  6. 성공/실패 관계없이 collect_log에 실행 결과 1행 기록 (CollectStats + SaveResult 병합)

오류 처리 정책 (F605, 저장 쪽):
- DB 연결 실패는 storage.db의 재시도 정책을 따른다
- 배치 내 개별 행 실패는 failed로 집계하고 해당 배치만 롤백, 다른 배치는 계속
"""

from common.models import Article, CollectStats, SaveResult  # noqa: F401


def save(articles: list[Article], stats: CollectStats) -> SaveResult:
    raise NotImplementedError


def _content_hash(title: str, summary: str | None) -> str:
    """TODO: title + summary 기준 해시 (예: sha256)."""
    raise NotImplementedError


def _log_collect_run(stats: CollectStats, result: SaveResult) -> None:
    """TODO: collect_log 테이블에 1행 기록."""
    raise NotImplementedError
