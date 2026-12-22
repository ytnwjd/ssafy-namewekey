/** AI 준비 플랜 위젯에서 쓰는 계산. */

export const PLAN_JOB_LIMIT = 3

/** 기준 공고 탭: 마감되지 않은 스크랩 공고를 앞에서 PLAN_JOB_LIMIT개. */
export function planJobs(scraps, limit = PLAN_JOB_LIMIT) {
  return (scraps ?? [])
    .filter((job) => !job.isClosed)
    .slice(0, limit)
    .map((job) => ({ id: job.id, title: job.title, companyName: job.companyName }))
}

/** 플랜 전체 예상 기간(주). */
export function totalWeeks(steps) {
  return (steps ?? []).reduce((sum, step) => sum + step.weeks, 0)
}

/** 위키 추가 요청 본문: 서버가 다시 검증하므로 slug · 할 일 · 기간만 보낸다. */
export function wikiSteps(steps) {
  return (steps ?? []).map((step) => ({
    skill: step.skill.slug,
    tasks: step.tasks,
    weeks: step.weeks,
  }))
}

/** 실패 문구. 서버 문구(한도 · AI 실패 · 부족 기술 없음)를 그대로 쓴다. */
export function planFailureMessage(
  error,
  fallback = '플랜을 만들지 못했어요. 잠시 후 다시 시도해 주세요.',
) {
  return error?.message || fallback
}
