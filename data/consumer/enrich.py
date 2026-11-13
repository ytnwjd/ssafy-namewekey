"""카테고리·키워드 가공 (담당: 유수정).

Flink에 의존하지 않는 순수 함수로 작성해 단위 테스트한다.

- 입력: 정제된 제목·요약
- 출력: category, keywords
- 규칙: config/categories.yaml
- 실패 시 기본값: category="기타", keywords=[]
"""
