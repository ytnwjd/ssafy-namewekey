// 기업 위키 화면에서 같이 쓰는 값 · 함수

/** 한 페이지의 카드 수. 서버 기본값과 같다. */
export const PAGE_SIZE = 20

/** 검색어 길이 제한 (서버와 같음). */
export const Q_MAX = 100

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

/** 홈페이지 주소. http(s)가 아니면 링크로 쓰지 않게 빈 값 (수집 데이터에 이상한 값이 와도 막는다). */
export function homepageLink(url = '') {
  return /^https?:\/\//i.test(url.trim()) ? url.trim() : ''
}

/** 홈페이지 주소를 짧게 (https:// · www. · 끝 / 빼기). */
export function homepageLabel(url = '') {
  return url
    .trim()
    .replace(/^https?:\/\//i, '')
    .replace(/^www\./i, '')
    .replace(/\/$/, '')
}

/** 카드 별칭. 앞의 2개만 보여 주고 나머지는 개수로. */
export function companyAliases(aliases = []) {
  return {
    shown: aliases.slice(0, ALIASES_SHOWN),
    rest: Math.max(aliases.length - ALIASES_SHOWN, 0),
  }
}

/** 기업 추가 입력 길이 제한 (서버와 같음). */
export const NAME_MAX = 100
export const ALIAS_MAX = 50
export const ALIASES_MAX = 10
export const INDUSTRY_MAX = 30

/** 비슷한 기업 안내에 보여 줄 수. */
export const SIMILAR_MAX = 5

/** 서버의 name_key와 같은 비교 키. 공백을 모두 빼고 소문자로. */
export function companyKey(value = '') {
  return value.replace(/\s+/g, '').toLowerCase()
}

/** 쉼표로 적은 별칭 → 목록. 빈 값 · 이름과 같은 값 · 겹치는 값(공백 · 대소문자 무시)은 뺀다. */
export function parseAliases(text = '', name = '') {
  const seen = new Set([companyKey(name)])
  const aliases = []

  for (const raw of text.split(',')) {
    const alias = raw.trim().replace(/\s+/g, ' ')
    const key = companyKey(alias)

    if (key && !seen.has(key)) {
      seen.add(key)
      aliases.push(alias)
    }
  }

  return aliases
}

export function createCompanyForm() {
  return { name: '', aliases: '', industry: '' }
}

/** 보내기 전 검사. 필드별 문구 (문제가 없으면 빈 객체). */
export function validateCompanyForm(form) {
  const errors = {}
  const name = form.name.trim()
  const aliases = parseAliases(form.aliases, name)

  if (!/[\p{L}\p{N}]/u.test(name)) {
    errors.name = '기업 이름을 입력해 주세요.'
  } else if (name.length > NAME_MAX) {
    errors.name = `기업 이름은 ${NAME_MAX}자까지 쓸 수 있어요.`
  }

  if (aliases.length > ALIASES_MAX) {
    errors.aliases = `다른 이름은 ${ALIASES_MAX}개까지 쓸 수 있어요.`
  } else if (aliases.some((alias) => alias.length > ALIAS_MAX)) {
    errors.aliases = `다른 이름은 하나에 ${ALIAS_MAX}자까지 쓸 수 있어요.`
  }

  if (form.industry.trim().length > INDUSTRY_MAX) {
    errors.industry = `업종은 ${INDUSTRY_MAX}자까지 쓸 수 있어요.`
  }

  return errors
}

/** 폼 → API 본문. */
export function toCompanyPayload(form) {
  const name = form.name.trim().replace(/\s+/g, ' ')

  return { name, aliases: parseAliases(form.aliases, name), industry: form.industry.trim() }
}

/** 서버 검사에서 나온 첫 문구. 별칭처럼 목록이면 안쪽까지 찾는다. */
function firstMessage(value) {
  if (typeof value === 'string') {
    return value
  }
  if (Array.isArray(value)) {
    return value.map(firstMessage).find(Boolean) ?? ''
  }
  if (value && typeof value === 'object') {
    return Object.values(value).map(firstMessage).find(Boolean) ?? ''
  }

  return ''
}

/** 추가 실패 → 필드 문구 · 전체 문구 · 겹치는 기업 후보. */
export function companySubmitError(error) {
  if (error?.code === 'COMPANY_DUPLICATED') {
    return { fields: {}, message: error.message, candidates: error.details?.candidates ?? [] }
  }

  if (error?.code === 'VALIDATION_ERROR') {
    const fields = {}

    for (const field of ['name', 'aliases', 'industry']) {
      const message = firstMessage(error.details?.[field])

      if (message) {
        fields[field] = message
      }
    }

    return {
      fields,
      message: Object.keys(fields).length ? '' : error.message,
      candidates: [],
    }
  }

  return { fields: {}, message: error?.message ?? '기업을 추가하지 못했어요.', candidates: [] }
}
