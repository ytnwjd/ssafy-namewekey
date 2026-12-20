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
