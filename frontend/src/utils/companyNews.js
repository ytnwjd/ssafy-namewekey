import { formatRelative } from '@/utils/date'

/** 기업 상세 뉴스 카드에서 한 번에 불러오는 기사 수 */
export const NEWS_PAGE_SIZE = 5

/** 분류를 못 정한 기사 (데이터 쪽 기본 분류) */
const OTHER_CATEGORY = '기타'

/** 분류 칩. 맨 앞은 전체(모든 분류 합계), 나머지는 서버 순서(많은 순)이고 기타는 맨 뒤 */
export function newsCategoryChips(categoryCounts = []) {
  const total = categoryCounts.reduce((sum, row) => sum + row.count, 0)
  const rows = [
    ...categoryCounts.filter((row) => row.category !== OTHER_CATEGORY),
    ...categoryCounts.filter((row) => row.category === OTHER_CATEGORY),
  ]

  return [
    { value: '', label: '전체', count: total },
    ...rows.map((row) => ({
      value: row.category,
      label: row.category,
      count: row.count,
    })),
  ]
}

/** 기사 출처 줄. 예: "예시일보 · 3시간 전" (언론사가 없으면 시간만) */
export function newsMeta(item, now = new Date()) {
  return [item.publisher, formatRelative(item.publishedAt, now)].filter(Boolean).join(' · ')
}

/** 더 보기로 받은 기사를 붙인다. 그 사이 새 기사가 들어와 겹친 기사는 한 번만 둔다 */
export function appendNews(items, more) {
  const seen = new Set(items.map((item) => item.id))
  return [...items, ...more.filter((item) => !seen.has(item.id))]
}
