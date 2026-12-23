/** AI 준비 플랜 위젯에서 쓰는 계산. */

export const PLAN_JOB_LIMIT = 3

/** 기준 공고를 찾을 때 한 번에 받는 스크랩 수 · 최대 페이지 (서버 page_size 최대 100) */
export const PLAN_SCRAP_PAGE_SIZE = 50
export const PLAN_SCRAP_MAX_PAGES = 10

/** 기준 공고 탭: 마감되지 않은 스크랩 공고를 앞에서 PLAN_JOB_LIMIT개. */
export function planJobs(scraps, limit = PLAN_JOB_LIMIT) {
  return (scraps ?? [])
    .filter((job) => !job.isClosed)
    .slice(0, limit)
    .map((job) => ({ id: job.id, title: job.title, companyName: job.companyName }))
}

/**
 * 모집 중인 스크랩 공고를 limit개 찾을 때까지 페이지를 이어 받는다.
 * 최근 스크랩이 모두 마감됐으면 첫 페이지만 봐서는 그 뒤의 모집 중 공고를 놓친다.
 * fetchPage(page, pageSize)는 { results, next }를 돌려준다.
 */
export async function loadPlanJobs(
  fetchPage,
  { limit = PLAN_JOB_LIMIT, pageSize = PLAN_SCRAP_PAGE_SIZE, maxPages = PLAN_SCRAP_MAX_PAGES } = {},
) {
  // 받는 사이 스크랩이 늘면 같은 공고가 다음 페이지에 또 올 수 있어 id로 한 번만 담는다
  const jobs = new Map()

  for (let page = 1; page <= maxPages; page += 1) {
    const { results = [], next = null } = (await fetchPage(page, pageSize)) ?? {}
    planJobs(results, results.length).forEach((job) => jobs.set(job.id, job))

    if (jobs.size >= limit || !next) {
      break
    }
  }

  return [...jobs.values()].slice(0, limit)
}

/** 플랜 전체 예상 기간(주). 숫자로 바꿀 수 없는 기간은 0주로 센다. */
export function totalWeeks(steps) {
  return (steps ?? []).reduce((sum, step) => {
    const weeks = Number(step?.weeks)
    return sum + (Number.isFinite(weeks) ? weeks : 0)
  }, 0)
}

/**
 * 위키 추가 요청 본문: 서버가 다시 검증하므로 slug · 할 일 · 기간만 보낸다.
 * 기술(slug)이 없는 단계는 서버가 받지 않으므로 뺀다.
 */
export function wikiSteps(steps) {
  return (steps ?? [])
    .filter((step) => step?.skill?.slug)
    .map((step) => ({
      skill: step.skill.slug,
      tasks: step.tasks,
      weeks: step.weeks,
    }))
}

/**
 * 실패 문구. 서버 공통 에러 형식의 message는 화면용 한국어 문구로 정해 둔 값이라 그대로 쓴다
 * (한도 · AI 실패 · 부족 기술 없음). 공통 형식이 아닌 응답 · 네트워크 오류는 client가 이미
 * 일반 문구로 바꿔 주고, 그 밖에 문구가 없으면 fallback을 쓴다.
 */
export function planFailureMessage(
  error,
  fallback = '플랜을 만들지 못했어요. 잠시 후 다시 시도해 주세요.',
) {
  return error?.message || fallback
}
