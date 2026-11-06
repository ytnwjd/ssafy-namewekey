"""네이버 뉴스 검색 Open API 수집원.

API 키(NAVER_CLIENT_ID/NAVER_CLIENT_SECRET) 발급 후, 실제 응답을 한 번
호출해 필드 구조를 확인하고 나서 구현한다 (추측 금지).

확인해야 할 것:
- 엔드포인트: https://openapi.naver.com/v1/search/news.json (가정, 호출로 재확인)
- 정렬 파라미터(sort=date 등)로 최신순 조회가 되는지
- 원문 URL로 쓸 필드 선택: originallink vs link
  (link가 네이버 뉴스 리다이렉트인 경우가 많아 원문 식별에 부적합할 수 있음 → 확인 필요)
- pubDate 포맷 (RFC 2822 추정 → 실제 값으로 검증)
- title/description에 섞인 <b> 태그, HTML 엔티티 처리 필요 여부

TODO: fetch(company_name: str, display: int = 20) -> list[dict]
    - requests로 호출, timeout=10, 실패 시 지수 백오프 재시도 최대 3회
    - 기업 단위 실패는 상위(collect.py)에서 errors로 집계하고 다음 기업으로 진행
TODO: to_raw_articles(api_items: list[dict], company_name: str) -> list[dict]
    - API 응답을 collector 내부 공통 raw 포맷으로 변환 (clean.py에서 최종 정제)
"""
