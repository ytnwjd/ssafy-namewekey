"""뉴스 RSS 수집원 (F606, 2번째 수집원).

실제 피드 URL 후보를 feedparser로 호출해 응답 구조를 확인한 뒤
구현한다. 후보는 페어와 상의해 1~2개로 좁힌다.

확인해야 할 것:
- entry.link가 원문 URL인지, 리다이렉트/단축 URL인지
  (리다이렉트라면 원문 URL을 얻을 수 없는 한계를 README에 명시)
- entry.summary / entry.description에 HTML이 섞여 있는지
- entry.published / published_parsed의 시간대 정보 유무
- 피드가 기업명 검색을 지원하는지, 아니면 카테고리/전체 피드만 지원하는지

TODO: fetch(feed_url: str) -> list[dict]
    - feedparser.parse(feed_url), timeout/재시도는 requests로 직접 받아 전달하는 방식 검토
TODO: to_raw_articles(entries: list[dict], source_name: str) -> list[dict]
"""
