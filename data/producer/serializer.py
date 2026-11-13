"""Article -> Kafka 메시지 (key, value) 직렬화.

- key  : article_id (정규화 URL의 SHA-256 hex) → 같은 기사는 항상 같은 파티션
- value: news.raw 공통 JSON (UTF-8). 형식은 common/message.py / docs/stream-contract.md
"""

from common import message
from common.models import Article


def serialize(article: Article) -> tuple[bytes, bytes]:
    """Article을 (key, value) bytes로 바꾼다.

    계약을 어기는 Article이면 common.message.MessageSchemaError (보내지 않고 건너뛸 대상).
    """
    payload = message.to_message(article)
    return payload["article_id"].encode("ascii"), message.dumps(payload)
