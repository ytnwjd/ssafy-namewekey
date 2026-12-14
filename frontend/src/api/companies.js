import client from '@/api/client'

/** 기업 목록. q는 이름 · 별칭 검색, ordering은 name(기본) · -last_edited_at */
export function fetchCompanies({ q, ordering, page, signal } = {}) {
  return client.get('/companies/', {
    // 빈 값은 undefined로 보내 쿼리에서 빠지게 한다
    params: { q: q || undefined, ordering: ordering || undefined, page },
    signal,
  })
}
