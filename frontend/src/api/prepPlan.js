import client from '@/api/client'

// 서버 GMS 호출 시간 제한(50초)보다 조금 길게 기다린다
export const PREP_PLAN_TIMEOUT_MS = 70_000

/** 공고 id 경로. 숫자 id가 아니면 잘못된 주소로 요청하지 않게 바로 실패한다. */
function jobPath(jobId) {
  if (!/^\d+$/.test(String(jobId ?? ''))) {
    throw new TypeError(`잘못된 공고 id: ${jobId}`)
  }
  return `/jobs/${jobId}/prep-plan/`
}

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
  return client.post(jobPath(jobId), null, { timeout: PREP_PLAN_TIMEOUT_MS })
}

/**
 * 만든 플랜을 내 위키 '취준 현황' 아래 하위 섹션으로 추가한다. 응답은 { documentId, sectionId }
 * steps는 utils/prepPlan의 wikiSteps 결과: [{ skill: 'docker', tasks: 'Compose로 띄우기', weeks: 1 }]
 */
export function addPrepPlanToWiki(jobId, steps) {
  return client.post(`${jobPath(jobId)}wiki/`, { steps })
}
