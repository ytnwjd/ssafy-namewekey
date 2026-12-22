// 메인 화면 위젯에서 쓰는 계산.

/** 우리 반 친구들 직군 필터 (와이어프레임 순서). value가 없으면 전체 */
export const ROLE_FILTERS = [
  { value: '', label: '전체' },
  { value: 'backend', label: '백엔드' },
  { value: 'frontend', label: '프론트엔드' },
  { value: 'data', label: '데이터' },
  { value: 'ai', label: 'AI' },
]

/** 희망 직군(1~3지망 어디든)에 role이 있는 친구만. role이 비면 그대로. */
export function filterClassmates(classmates = [], role = '') {
  if (!role) {
    return classmates
  }
  return classmates.filter((card) =>
    (card.owner?.desiredRoles ?? []).some((item) => item.slug === role),
  )
}

/** 카드 아래 한 줄: 1지망 직군 이름. 없으면 빈 값. */
export function primaryRoleName(owner) {
  return owner?.desiredRoles?.[0]?.name ?? ''
}

const DAY = 24 * 60 * 60 * 1000

/** 마감까지 남은 날 (오늘 마감이면 0). 날짜 단위로 센다. */
export function daysLeft(deadlineAt, now = new Date()) {
  const end = new Date(deadlineAt)
  const startOfToday = new Date(now.getFullYear(), now.getMonth(), now.getDate())
  const startOfEnd = new Date(end.getFullYear(), end.getMonth(), end.getDate())
  return Math.round((startOfEnd - startOfToday) / DAY)
}

/** D-day 표시. 0이면 D-DAY */
export function dDayLabel(days) {
  return days === 0 ? 'D-DAY' : `D-${days}`
}

/** 3일 이하로 남으면 강조한다 (와이어프레임 기준) */
export const URGENT_DAYS = 3

/** 스크랩 중 아직 안 지난 마감일이 있는 공고를 마감 가까운 순으로 limit개. */
export function upcomingDeadlines(scraps = [], { now = new Date(), limit = 5 } = {}) {
  return scraps
    .filter(
      (job) =>
        job.deadlineAt && !job.isClosed && !job.isAlwaysOpen && new Date(job.deadlineAt) >= now,
    )
    .map((job) => ({ ...job, daysLeft: daysLeft(job.deadlineAt, now) }))
    .filter((job) => job.daysLeft >= 0)
    .sort((a, b) => new Date(a.deadlineAt) - new Date(b.deadlineAt))
    .slice(0, limit)
}

/** 브리핑 아래 요약 문장. 숫자가 다 0이면 시작을 권한다. */
export function briefingSummary(briefing) {
  if (!briefing) {
    return ''
  }
  const { newPostCount = 0, wikiEditCount = 0, classmateCount = 0 } = briefing
  if (!newPostCount && !wikiEditCount) {
    return `우리 반 ${classmateCount}명과 함께해요. 오늘 첫 자료나 위키 편집을 남겨 보세요.`
  }
  return `이번 주 새 자료 ${newPostCount}개, 오늘 위키 편집 ${wikiEditCount}번이 있었어요.`
}

/** 스크랩 마감 임박을 찾을 때 한 번에 받는 개수 · 최대 페이지 (서버 page_size 최대 100) */
export const SCRAP_PAGE_SIZE = 50
export const SCRAP_MAX_PAGES = 10

/**
 * 마감 임박 스크랩을 limit개 찾을 때까지 페이지를 이어 받는다.
 * 목록이 마감일 순이라 앞쪽에 이미 지난 공고가 몰려 있을 수 있다. 첫 페이지만 보면 그 뒤의
 * 마감 임박 공고를 놓친다. 마감일이 있는 공고가 끝나면(상시 · 마감일 없음) 더 받지 않는다.
 * fetchPage(page, pageSize)는 { results, next }를 돌려준다.
 */
export async function loadUpcomingScraps(
  fetchPage,
  { now = new Date(), limit = 5, pageSize = SCRAP_PAGE_SIZE, maxPages = SCRAP_MAX_PAGES } = {},
) {
  const scraps = []

  for (let page = 1; page <= maxPages; page += 1) {
    const { results = [], next = null } = await fetchPage(page, pageSize)
    scraps.push(...results)

    const enough = upcomingDeadlines(scraps, { now, limit }).length >= limit
    const datedOver = results.some((job) => job.isAlwaysOpen || !job.deadlineAt)

    if (enough || datedOver || !next) {
      break
    }
  }

  return upcomingDeadlines(scraps, { now, limit })
}

/**
 * 최근 위키 소식 한 줄. 예: 이유진 님이 유수정 위키에 "어록" 섹션을 추가했어요
 * 주인이 자기 위키를 고치면 '자기 위키', 탈퇴한 사람이면 '탈퇴한 사용자가'.
 */
export function wikiEditMessage(edit) {
  const who = edit.editor?.name ? `${edit.editor.name} 님이` : '탈퇴한 사용자가'
  const where = edit.byOwner ? '자기 위키' : `${edit.document.title} 위키`
  return edit.isNew
    ? `${who} ${where}에 "${edit.heading}" 섹션을 추가했어요`
    : `${who} ${where}의 "${edit.heading}" 섹션을 수정했어요`
}
