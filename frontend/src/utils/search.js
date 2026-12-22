// 통합 검색 (헤더 검색창 · 검색 결과 화면)에서 같이 쓰는 값 · 함수

/** 검색어 길이 제한 (서버와 같음). */
export const Q_MAX = 100

/** 종류별 탭의 한 페이지 결과 수. 서버 기본값과 같다. */
export const PAGE_SIZE = 10

/** 전체 탭에서 종류마다 보여 주는 수 (서버가 정한다). */
export const OVERVIEW_SIZE = 3

/** 결과 종류. 전체 탭은 이 순서로 묶어 보여 준다. */
export const SEARCH_KINDS = [
  { value: 'wiki', label: '위키' },
  { value: 'posts', label: '자료' },
  { value: 'jobs', label: '공고' },
]

export const SEARCH_TABS = [{ value: 'all', label: '전체' }, ...SEARCH_KINDS]

const DEFAULT_TYPE = 'all'

const firstOf = (value) => (Array.isArray(value) ? value[0] : value)

/** 검색어 정리: 공백을 하나로 줄이고 길이 제한까지 자른다 (서버와 같은 규칙). */
export function normalizeKeyword(text = '') {
  return String(text).split(/\s+/).filter(Boolean).join(' ').slice(0, Q_MAX)
}

/** 주소 쿼리 → 검색 조건. 주소는 사용자가 직접 고칠 수 있어서 잘못된 값은 기본값으로 */
export function parseSearchQuery(query = {}) {
  const q = firstOf(query.q)
  const type = firstOf(query.type)
  const page = Number.parseInt(firstOf(query.page), 10)
  const isTab = SEARCH_TABS.some((tab) => tab.value === type)

  return {
    q: typeof q === 'string' ? normalizeKeyword(q) : '',
    type: isTab ? type : DEFAULT_TYPE,
    // 전체 탭에는 페이지가 없다
    page: isTab && type !== DEFAULT_TYPE && Number.isInteger(page) && page > 0 ? page : 1,
  }
}

/** 검색 조건 → 주소 쿼리. 기본값(전체 탭 · 1페이지)은 뺀다. */
export function toSearchQuery({ q = '', type = DEFAULT_TYPE, page = 1 } = {}) {
  const query = { q: normalizeKeyword(q) }

  if (type !== DEFAULT_TYPE) {
    query.type = type
    if (page > 1) {
      query.page = String(page)
    }
  }

  return query
}

/** 검색창에 채울 검색어: 검색 결과 화면이면 주소의 검색어, 다른 화면이면 빈 값. */
export function searchBoxText(route) {
  return route?.name === 'search' ? parseSearchQuery(route.query).q : ''
}

/**
 * 검색창에서 검색했을 때 갈 곳. 검색 결과 전체 탭 1페이지로 간다 (다시 검색하면 탭 · 페이지 초기화).
 * 정리한 검색어가 비면 null (이동하지 않는다).
 */
export function searchLocation(text) {
  const q = normalizeKeyword(text)
  return q ? { name: 'search', query: toSearchQuery({ q }) } : null
}

/**
 * 서버가 준 하이라이트 HTML을 화면에 넣을 수 있게 다시 막는다.
 * 서버는 본문을 이스케이프하고 검색어만 <mark>로 감싸 주지만, 혹시 다른 태그가 섞여 와도
 * 실행되지 않게 <mark> · </mark> 말고는 꺾쇠를 모두 글자로 바꾼다.
 * (&lt; 같은 엔티티는 그대로 두어야 두 번 이스케이프되지 않는다. 엔티티로는 태그가 생기지 않는다)
 */
export function safeHighlight(html = '') {
  return String(html ?? '')
    .split(/(<\/?mark>)/)
    .map((part) =>
      part === '<mark>' || part === '</mark>'
        ? part
        : part.replaceAll('<', '&lt;').replaceAll('>', '&gt;'),
    )
    .join('')
}

/**
 * 미리보기에서 마크다운 기호를 걷어 낸다. 위키 · 자료 본문은 마크다운 원문으로 색인돼서
 * 조각에 **굵게** · `코드` · # 제목 · [링크](주소) 기호가 그대로 보인다. 조각이 문장 중간에서 잘려
 * 앞에 남는 문장 부호도 뺀다. (safeHighlight를 거친 HTML에 쓴다)
 */
export function cleanSnippet(html = '') {
  return String(html ?? '')
    .replace(/!?\[([^\]]*)\]\([^)]*\)/g, '$1')
    .replaceAll('**', '')
    .replaceAll('~~', '')
    .replaceAll('`', '')
    .replace(/(^|\s)#{1,6}\s/g, '$1')
    .replace(/^[\s.,;:·*>|-]+/, '')
    .trim()
}

/** 결과를 누르면 갈 화면. 기업 위키는 기업 상세에서 본다. */
export function resultLink(kind, item) {
  if (kind === 'wiki') {
    return item.docType === 'company' && item.companyId
      ? { name: 'company-detail', params: { id: String(item.companyId) } }
      : { name: 'wiki-document', params: { id: String(item.id) } }
  }
  if (kind === 'posts') {
    return { name: 'post-detail', params: { id: String(item.id) } }
  }
  return { name: 'job-detail', params: { id: String(item.id) } }
}

/** 종류 이름. 모르는 값이면 그대로 */
export function kindLabel(kind) {
  return SEARCH_KINDS.find((option) => option.value === kind)?.label ?? kind
}

/** 검색 실패 문구. 검색 엔진이 꺼져 있을 때(503)는 잠시 뒤 다시 하라고 안내한다. */
export function searchErrorMessage(error) {
  if (error?.code === 'SEARCH_UNAVAILABLE') {
    return '검색을 잠시 쓸 수 없어요. 잠시 후 다시 시도해 주세요.'
  }
  return error?.message || '검색 결과를 불러오지 못했어요.'
}
