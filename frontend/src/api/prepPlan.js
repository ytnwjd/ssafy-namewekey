import client from '@/api/client'

/** AI 준비 플랜 오늘 사용량 { used, limit } */
export function fetchPrepPlanUsage({ signal } = {}) {
  return client.get('/jobs/prep-plan/usage/', { signal })
}

/**
 * 공고 하나의 부족 기술로 학습 순서를 만든다 (저장하지 않음). 수십 초 걸릴 수 있다.
 * 부족 기술이 없으면 400 PREP_PLAN_NOTHING_MISSING, 한도를 넘으면 429 PREP_PLAN_LIMIT,
 * AI가 답하지 못하면 502 LLM_UNAVAILABLE
 */
export function generatePrepPlan(jobId) {
  return client.post(`/jobs/${jobId}/prep-plan/`)
}

/** 만든 플랜을 내 위키 '취준 현황' 아래 하위 섹션으로 추가한다. { documentId, sectionId } */
export function addPrepPlanToWiki(jobId, steps) {
  return client.post(`/jobs/${jobId}/prep-plan/wiki/`, { steps })
}
