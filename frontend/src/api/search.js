import client from '@/api/client'

/**
 * 통합 검색. type은 all(기본, 종류마다 앞의 3개와 찾은 수) · wiki · posts · jobs(페이지 단위).
 * ES가 꺼져 있거나 응답하지 않으면 503 SEARCH_UNAVAILABLE
 */
export function fetchSearch({ q, type, page, pageSize, signal } = {}) {
  const typed = type && type !== 'all'

  return client.get('/search/', {
    // 전체 탭은 페이지가 없어서 type · page를 보내지 않는다 (pageSize는 client가 page_size로 바꿈)
    params: {
      q,
      type: typed ? type : undefined,
      page: typed ? page : undefined,
      pageSize: typed ? pageSize : undefined,
    },
    signal,
  })
}
