import client from '@/api/client'

/** AI 자소서 재료: 내 위키 섹션 · 보유 기술 · 기업 위키 섹션 · 이 기업의 내 스크랩 공고 · 오늘 쓴 횟수 */
export function fetchCoverLetterMaterials(companyId, { signal } = {}) {
  return client.get('/cover-letters/materials/', { params: { companyId }, signal })
}

/**
 * AI 자소서 초안 생성. 수십 초 걸릴 수 있다.
 * 하루 한도를 넘으면 429 COVER_LETTER_LIMIT, AI가 답하지 못하면 502 LLM_UNAVAILABLE
 */
export function generateCoverLetter(payload, { signal } = {}) {
  return client.post('/cover-letters/drafts/', payload, { signal })
}

/** 내 자소서 초안 목록(최근 수정순)과 기업별 개수. companyId가 없으면 모든 기업. */
export function fetchCoverLetterDrafts({ companyId } = {}, { signal } = {}) {
  return client.get('/cover-letters/drafts/', { params: { companyId }, signal })
}

/** 내 자소서 초안 상세: 문항 · 답변 · 고른 재료. 남의 초안은 404 */
export function fetchCoverLetterDraft(id, { signal } = {}) {
  return client.get(`/cover-letters/drafts/${id}/`, { signal })
}

/** 초안 저장: 제목과 문항별 소제목 · 답변. body: { title?, questions?: [{ id, title?, answer? }] } */
export function saveCoverLetterDraft(id, body) {
  return client.patch(`/cover-letters/drafts/${id}/`, body)
}

export function deleteCoverLetterDraft(id) {
  return client.delete(`/cover-letters/drafts/${id}/`)
}
