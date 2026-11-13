"""기사 임베딩 생성 (담당: 유수정).

Flink에 의존하지 않는 순수 모듈로 작성해 단위 테스트한다.

- 모델: GMS text-embedding-3-small (1536차원), 모델명·차원은 .env
- 입력: 정제된 title + summary (요약이 없으면 제목만)
- 배치 호출, timeout, 최대 3회 재시도
- 재시도 후에도 실패하면 예외로 알린다 (가짜 벡터를 반환하지 않음)
  -> 호출 측(Flink Job)이 embedding_status='failed'로 기록하고 backfill로 재처리
"""
