"""임베딩 실패·누락 재처리 (담당: 임승화).

embedding_status가 failed / pending 이거나 embedding이 NULL인 기사를 다시 임베딩한다.
기존에 저장된 기사도 이 스크립트로 채운다.

사용 예:
  python -m consumer.backfill
"""
