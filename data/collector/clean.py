"""정제 순수 함수 모음. 외부 I/O 없음 — pytest로 테스트한다.

시간대 기준: 원본에 timezone 정보가 없으면 KST(Asia/Seoul)로 간주하고,
저장 시에는 UTC로 변환한다(실제 변환은 storage 또는 Article 생성 시점에서 수행).
"""

from datetime import datetime


def strip_html(text: str | None) -> str | None:
    """HTML 태그 제거 + 엔티티 복원 + 공백 정리.

    TODO: re 또는 html.parser로 태그 제거, html.unescape로 엔티티 복원,
    연속 공백/개행을 단일 공백으로 정리.
    """
    raise NotImplementedError


def parse_datetime(value: str | None) -> datetime | None:
    """여러 날짜 형식을 timezone-aware datetime으로 변환.

    TODO: RFC 2822(RSS pubDate), ISO 8601 등 후보 포맷을 순차 시도.
    timezone 정보가 없으면 KST(Asia/Seoul)로 간주해 부여.
    모두 실패하면 None을 반환(호출 측에서 collected_at으로 대체).
    """
    raise NotImplementedError


def normalize_url(url: str) -> str:
    """원문 URL 정규화 — 중복 판별 기준(F604)이 되므로 정확해야 한다.

    TODO: 호스트 소문자화, utm_* 등 추적 쿼리 파라미터 제거,
    끝 슬래시·프래그먼트(#...) 제거.
    """
    raise NotImplementedError


def validate(article_dict: dict) -> bool:
    """url, title이 없으면 False. 나머지 필드는 없어도 통과."""
    raise NotImplementedError
