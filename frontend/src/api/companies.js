import client from '@/api/client'

/** 기업 목록. q는 이름 · 별칭 검색, ordering은 name(기본) · -last_edited_at */
export function fetchCompanies({ q, ordering, page, pageSize, signal } = {}) {
  return client.get('/companies/', {
    // 빈 값은 undefined로 보내 쿼리에서 빠지게 한다 (pageSize는 client가 page_size로 바꿈)
    params: { q: q || undefined, ordering: ordering || undefined, page, pageSize },
    signal,
  })
}

/** 기업 추가. 이름 · 별칭이 겹치면 409 COMPANY_DUPLICATED (details.candidates) */
export function createCompany(payload) {
  return client.post('/companies/', payload)
}
