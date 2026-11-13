"""Kafka 공통 메시지 스키마 (담당: 유수정, 필드는 팀원과 합의).

Producer가 보내고 Flink Job이 읽는 기업 뉴스 JSON의 형태를 한 곳에서 정한다.
필드·형식을 바꿀 때는 docs/stream-contract.md와 함께 수정하고 팀원과 먼저 합의한다.

- Article -> 메시지 dict 변환 (Producer)
- 메시지 dict -> 구조 검증 (Flink Job)
- 필드: article_id, url, source, title, summary, publisher,
        published_at(ISO 8601 UTC), collected_at(ISO 8601 UTC), companies, schema_version
"""
