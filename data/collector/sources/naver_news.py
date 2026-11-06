"""NAVER API HUB 뉴스 검색 수집원.

Naver Cloud Platform의 "NAVER API HUB"로 발급받은 키를 쓴다. 

- 엔드포인트: https://naverapihub.apigw.ntruss.com/search/v1/news
- 인증 헤더: X-NCP-APIGW-API-KEY-ID / X-NCP-APIGW-API-KEY
- 정렬: sort=date 로 최신순 조회 가능 (sim=정확도순이 기본값)

응답 필드:
- items[].title, items[].description : <b> 태그로 검색어가 하이라이트됨, HTML 엔티티(&quot; 등) 포함
- items[].originallink : 실제 언론사 원문 URL
- items[].link : 네이버뉴스 리다이렉트인 경우가 많음 (n.news.naver.com/...).
  원문 URL로는 originallink를 우선 쓰고, 비어 있으면 link로 대체한다.
- items[].pubDate : "Fri, 06 Nov 2026 15:56:00 +0900" 형식 (RFC 2822, 시간대 포함)
- 언론사명(publisher)을 주는 필드는 없음 — publisher는 None으로 둔다.
"""

import time

import requests

_ENDPOINT = "https://naverapihub.apigw.ntruss.com/search/v1/news"
_TIMEOUT = 10
_MAX_RETRIES = 3


def fetch(client_id: str, client_secret: str, query: str, display: int = 20) -> list[dict]:
    """기업명으로 뉴스를 검색해 API 원본 item 목록을 반환한다.

    실패 시 지수 백오프(1·2·4초)로 최대 3회 재시도한다. 
    그래도 실패하면 requests.RequestException을 그대로 던진다 
    — 호출 측(collect.py)이 이 기업/수집원만 건너뛰고 CollectStats.errors에 기록해야 한다.
    """
    headers = {
        "X-NCP-APIGW-API-KEY-ID": client_id,
        "X-NCP-APIGW-API-KEY": client_secret,
    }
    params = {"query": query, "display": display, "sort": "date"}

    last_error: Exception | None = None
    for attempt in range(_MAX_RETRIES):
        try:
            resp = requests.get(_ENDPOINT, headers=headers, params=params, timeout=_TIMEOUT)
            resp.raise_for_status()
            return resp.json().get("items", [])
        except requests.RequestException as exc:
            last_error = exc
            if attempt < _MAX_RETRIES - 1:
                time.sleep(2**attempt)
    raise last_error


def to_raw_articles(api_items: list[dict], company_name: str) -> list[dict]:
    """API 응답 item을 clean.py가 처리할 수 있는 내부 raw 포맷으로 변환한다.

    title/summary는 아직 HTML 태그·엔티티가 섞여 있는 원본 그대로 둔다
    strip_html은 clean.py에서 처리. 
    url도 정규화 전 원본 그대로 둔다.
    normalize_url은 clean.py에서 처리.
    """
    raw_articles = []
    for item in api_items:
        url = item.get("originallink") or item.get("link")
        raw_articles.append(
            {
                "url": url,
                "source": "naver_news",
                "title": item.get("title"),
                "summary": item.get("description"),
                "publisher": None,
                "published_raw": item.get("pubDate"),
                "companies": [company_name],
            }
        )
    return raw_articles
