// 자료 공유 화면에서 같이 쓰는 값 · 함수

export const TITLE_MAX = 150
export const BODY_MAX = 50000
export const TAG_MAX = 30
export const TAGS_MAX = 10
export const TAGS_FULL_MESSAGE = `태그는 ${TAGS_MAX}개까지 달 수 있어요.`
export const PAGE_SIZE = 20

export const CATEGORY_OPTIONS = [
  { value: 'coding_test', label: '코테' },
  { value: 'interview', label: '면접' },
  { value: 'cover_letter', label: '자소서' },
  { value: 'tech', label: '기술' },
  { value: 'etc', label: '기타' },
]

export const ORDERING_OPTIONS = [
  { value: '-published_at', label: '최신순' },
  { value: '-like_count', label: '좋아요순' },
]

const DEFAULT_ORDERING = ORDERING_OPTIONS[0].value

/** 종류 이름. 모르는 값이면 그대로 */
export function categoryLabel(value) {
  return CATEGORY_OPTIONS.find((option) => option.value === value)?.label ?? value
}

/** 작성자 이름. 탈퇴했으면 author가 null */
export function authorName(author) {
  return author?.name ?? '탈퇴한 사용자'
}

const firstOf = (value) => (Array.isArray(value) ? value[0] : value)

/** 주소 쿼리 → 목록 조건. 잘못된 값은 기본값으로 */
export function parseListQuery(query) {
  const category = firstOf(query.category)
  const ordering = firstOf(query.ordering)
  const page = Number.parseInt(firstOf(query.page), 10)

  return {
    category: CATEGORY_OPTIONS.some((option) => option.value === category) ? category : '',
    tag: (firstOf(query.tag) ?? '').trim(),
    q: (firstOf(query.q) ?? '').trim(),
    ordering: ORDERING_OPTIONS.some((option) => option.value === ordering)
      ? ordering
      : DEFAULT_ORDERING,
    drafts: firstOf(query.drafts) === '1',
    page: page > 0 ? page : 1,
  }
}

/** 목록 조건 → 주소 쿼리. 기본값은 빼서 주소를 짧게 둔다 */
export function toListQuery(filters) {
  const query = {}

  if (filters.category) query.category = filters.category
  if (filters.tag) query.tag = filters.tag
  if (filters.q) query.q = filters.q
  if (filters.ordering && filters.ordering !== DEFAULT_ORDERING) query.ordering = filters.ordering
  if (filters.drafts) query.drafts = '1'
  if (filters.page > 1) query.page = String(filters.page)

  return query
}

/** 목록 조건 → API 파라미터 */
export function toListParams(filters) {
  const params = { page: filters.page, page_size: PAGE_SIZE }

  if (filters.drafts) {
    params.status = 'draft'
  } else {
    params.ordering = filters.ordering
  }
  if (filters.category) params.category = filters.category
  if (filters.tag) params.tag = filters.tag
  if (filters.q) params.q = filters.q

  return params
}

/** 입력한 태그 하나를 정리한다. 앞의 #과 공백을 뺀다 */
export function normalizeTag(value) {
  return value.trim().replace(/^#+/, '').trim()
}

/** 태그를 더한 새 목록. 비었거나 이미 있으면(대소문자 무시) 그대로 */
export function addTag(tags, value) {
  const tag = normalizeTag(value)

  if (!tag || tags.some((item) => item.toLowerCase() === tag.toLowerCase())) {
    return tags
  }

  return [...tags, tag]
}

/** 편집 화면 초기값. post가 없으면 새 글 */
export function createPostDraft(post = null) {
  return {
    category: post?.category ?? '',
    title: post?.title ?? '',
    body: post?.body ?? '',
    tags: [...(post?.tags ?? [])],
  }
}

/** 저장 전에 화면에서 먼저 막을 문제. 없으면 빈 객체 */
export function validatePostDraft(draft) {
  const errors = {}

  if (!draft.category) errors.category = '종류를 골라 주세요.'
  if (!draft.title.trim()) errors.title = '제목을 입력해 주세요.'
  else if (draft.title.trim().length > TITLE_MAX) {
    errors.title = `제목은 ${TITLE_MAX}자까지 쓸 수 있어요.`
  }
  if (draft.tags.length > TAGS_MAX) errors.tags = TAGS_FULL_MESSAGE

  return errors
}

/** 저장 요청 본문 */
export function toPostPayload(draft, status) {
  return {
    category: draft.category,
    title: draft.title.trim(),
    body: draft.body,
    tags: draft.tags,
    status,
  }
}

/**
 * 수정 요청 본문. 불러온 값과 달라진 필드만 보낸다.
 * 다른 화면에서 같은 글을 고쳤을 때, 여기서 안 건드린 필드를 옛 값으로 덮지 않으려는 것.
 * 상태는 임시 저장 글을 게시할 때처럼 바뀔 때만 보낸다.
 */
export function toPostPatch(draft, original, status, currentStatus) {
  const next = toPostPayload(draft, status)
  const before = toPostPayload(original, currentStatus)

  return Object.fromEntries(
    Object.entries(next).filter(
      ([field, value]) => JSON.stringify(value) !== JSON.stringify(before[field]),
    ),
  )
}

/** 처음 값과 달라졌는지 (나가기 전 확인용) */
export function isPostDraftDirty(draft, original) {
  return JSON.stringify(draft) !== JSON.stringify(original)
}

/** 좋아요를 누를 수 있는 글인지 (게시된 글만. 임시 저장 · 숨긴 글은 서버도 404) */
export function canLikePost(post) {
  return post.status === 'published' && !post.isHidden
}

/** 좋아요 버튼을 눌렀을 때 응답 전에 먼저 보여 줄 상태 */
export function toggledLike({ isLiked, likeCount }) {
  return { isLiked: !isLiked, likeCount: Math.max(0, likeCount + (isLiked ? -1 : 1)) }
}
