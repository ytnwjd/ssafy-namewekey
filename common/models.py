"""A·B 공통 데이터 계약.

수집(collector)과 저장(storage)이 주고받는 데이터 형태를 고정한다.
이 파일의 필드를 바꿔야 하면 코드 수정 전에 페어와 먼저 합의한다.
"""

from dataclasses import dataclass, field
from datetime import datetime


@dataclass
class Article:
    url: str  # 정규화된 원문 URL (utm_* 등 추적 파라미터 제거). 중복 판별 기준
    source: str  # 수집원 이름 (예: "naver_news", "rss_xxx")
    title: str  # HTML 태그·엔티티 제거된 제목 (필수)
    summary: str | None  # HTML 제거된 요약 (없으면 None)
    publisher: str | None  # 언론사 (없으면 None)
    published_at: datetime  # timezone-aware. 없으면 collected_at으로 대체
    collected_at: datetime  # timezone-aware (UTC)
    companies: list[str] = field(default_factory=list)  # 매칭된 관심 기업 이름 (없으면 빈 리스트)


@dataclass
class CollectStats:
    source: str
    started_at: datetime
    finished_at: datetime
    fetched: int  # 수집원에서 받은 원본 건수
    valid: int  # 정제·검증 통과 건수
    skipped: int  # 검증 실패로 건너뛴 건수
    errors: list[str] = field(default_factory=list)  # 오류 메시지 요약


@dataclass
class SaveResult:
    inserted: int
    updated: int
    unchanged: int
    failed: int
    errors: list[str] = field(default_factory=list)
