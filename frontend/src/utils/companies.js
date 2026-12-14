// 기업 위키 화면에서 같이 쓰는 값 · 함수

/** 한 페이지의 카드 수. 서버 기본값과 같다. */
export const PAGE_SIZE = 20

/** 검색어 길이 제한 (서버와 같음). */
export const Q_MAX = 50

/** 카드에 보여 줄 별칭 수. 나머지는 +n */
const ALIASES_SHOWN = 2

export const ORDERING_OPTIONS = [
  { value: 'name', label: '이름순' },
  { value: '-last_edited_at', label: '최근 편집순' },
]

const DEFAULT_ORDERING = ORDERING_OPTIONS[0].value

const firstOf = (value) => (Array.isArray(value) ? value[0] : value)

/** 주소 쿼리 → 목록 조건. 주소는 사용자가 직접 고칠 수 있어서 잘못된 값은 기본값으로 */
export function parseCompanyQuery(query = {}) {
  const q = firstOf(query.q)
  const ordering = firstOf(query.ordering)
  const page = Number.parseInt(firstOf(query.page), 10)

  return {
    q: typeof q === 'string' ? q.trim() : '',
    ordering: ORDERING_OPTIONS.some((option) => option.value === ordering)
      ? ordering
      : DEFAULT_ORDERING,
    page: Number.isInteger(page) && page > 0 ? page : 1,
  }
}

/** 목록 조건 → 주소 쿼리. 기본값(빈 검색어 · 이름순 · 1페이지)은 뺀다. */
export function toCompanyQuery({ q = '', ordering = DEFAULT_ORDERING, page = 1 } = {}) {
  const query = {}

  if (q.trim()) {
    query.q = q.trim()
  }
  if (ordering !== DEFAULT_ORDERING) {
    query.ordering = ordering
  }
  if (page > 1) {
    query.page = String(page)
  }

  return query
}

/** 로고가 없을 때 보여 줄 글자. 영문은 대문자로. */
export function companyInitial(name = '') {
  return name.trim().charAt(0).toUpperCase() || '?'
}

/** 카드 별칭. 앞의 2개만 보여 주고 나머지는 개수로. */
export function companyAliases(aliases = []) {
  return {
    shown: aliases.slice(0, ALIASES_SHOWN),
    rest: Math.max(aliases.length - ALIASES_SHOWN, 0),
  }
}
