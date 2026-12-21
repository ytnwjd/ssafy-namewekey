// 자료 공유 AI 초안 · 태그 추천 화면 규칙
import { addTag, TAGS_MAX } from '@/utils/posts'

export const MEMO_MIN = 20
export const MEMO_MAX = 8000
export const TAG_SOURCE_MIN = 10

/** 오늘 남은 횟수. 사용량을 아직 모르면 null */
export function remainingOf(usage) {
  return usage ? Math.max(0, usage.limit - usage.used) : null
}

/** 메모 검사. 문제가 없으면 빈 문자열 */
export function memoError(memo) {
  const length = memo.trim().length
  if (length < MEMO_MIN) {
    return `메모를 ${MEMO_MIN}자 이상 붙여 넣어 주세요.`
  }
  if (memo.length > MEMO_MAX) {
    return `메모는 ${MEMO_MAX}자까지 넣을 수 있어요.`
  }
  return ''
}

/** 초안을 채우면 이미 쓴 제목 · 본문이 바뀌는지 (덮어쓰기 전에 묻는다) */
export function willOverwrite(draft) {
  return Boolean(draft.title.trim() || draft.body.trim())
}

/** 태그를 이어 붙인다. 이미 있는 태그(대소문자 무시)는 빼고 최대 개수까지 */
export function mergeTags(tags, extra) {
  return extra.reduce(
    (result, tag) => (result.length >= TAGS_MAX ? result : addTag(result, tag)),
    tags,
  )
}

/** AI 초안을 편집 중인 글에 채운다. 종류는 그대로, 태그는 기존 태그 뒤에 이어 붙인다 */
export function applyAiDraft(draft, result) {
  return {
    ...draft,
    title: result.title,
    body: result.body,
    tags: mergeTags(draft.tags, result.tags),
  }
}

/**
 * AI 초안을 요청한다. 기다리는 동안 종류가 바뀌면 그 응답은 지금 글에 맞지 않으니 쓰지 않는다.
 * create(payload)는 API 호출, currentCategory()는 응답이 온 시점의 종류를 돌려준다.
 * 결과: { result, stale }. stale이면 사용량만 반영하고 편집기에는 채우지 않는다
 */
export async function requestAiDraft({ category, memo, create, currentCategory }) {
  const result = await create({ category, memo })
  return { result, stale: currentCategory() !== category }
}

export const STALE_DRAFT_MESSAGE =
  '초안을 만드는 사이 종류가 바뀌어서 채우지 않았어요. 다시 만들어 주세요.'

/** 추천 태그 중 아직 안 넣은 것만 */
export function newSuggestions(tags, suggested) {
  const taken = new Set(tags.map((tag) => tag.toLowerCase()))
  return suggested.filter((tag) => !taken.has(tag.toLowerCase()))
}

/** 태그 추천을 할 만큼 글이 있는지 */
export function canSuggestTags(draft) {
  return (draft.title + draft.body).trim().length >= TAG_SOURCE_MIN
}

/** AI 요청 실패 문구. 한도 초과면 남은 횟수를 0으로 볼 수 있게 limitReached를 준다 */
export function aiFailure(failure) {
  return {
    message: failure.message || 'AI가 지금 답하지 못했어요. 잠시 후 다시 시도해 주세요.',
    limitReached: failure.code === 'POST_AI_LIMIT',
  }
}
