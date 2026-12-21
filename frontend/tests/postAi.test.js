import { describe, expect, it } from 'vitest'

import {
  aiFailure,
  applyAiDraft,
  canSuggestTags,
  MEMO_MAX,
  memoError,
  mergeTags,
  newSuggestions,
  remainingOf,
  willOverwrite,
} from '@/utils/postAi'
import { TAGS_MAX } from '@/utils/posts'

const draft = (overrides = {}) => ({
  category: 'coding_test',
  title: '',
  body: '',
  tags: [],
  ...overrides,
})

describe('remainingOf', () => {
  it('남은 횟수를 0 아래로 내리지 않고, 모르면 null', () => {
    expect(remainingOf({ used: 3, limit: 20 })).toBe(17)
    expect(remainingOf({ used: 25, limit: 20 })).toBe(0)
    expect(remainingOf(null)).toBeNull()
  })
})

describe('memoError', () => {
  it('짧거나 긴 메모를 막는다', () => {
    expect(memoError('   짧은 메모   ')).toMatch('20자 이상')
    expect(memoError('가'.repeat(MEMO_MAX + 1))).toMatch(`${MEMO_MAX}자까지`)
    expect(memoError('백준 1260 DFS와 BFS 정렬 안 해서 틀림')).toBe('')
  })
})

describe('applyAiDraft', () => {
  it('제목 · 본문은 바꾸고 종류는 두고, 태그는 기존 뒤에 중복 없이 붙인다', () => {
    const result = applyAiDraft(draft({ title: '옛 제목', tags: ['bfs'] }), {
      title: '새 제목',
      body: '## 문제 요약',
      tags: ['BFS', 'DFS'],
    })

    expect(result).toEqual({
      category: 'coding_test',
      title: '새 제목',
      body: '## 문제 요약',
      tags: ['bfs', 'DFS'],
    })
  })

  it('태그는 최대 개수까지만', () => {
    const full = Array.from({ length: TAGS_MAX - 1 }, (_, i) => `t${i}`)

    expect(mergeTags(full, ['a', 'b', 'c'])).toHaveLength(TAGS_MAX)
  })
})

describe('willOverwrite', () => {
  it('제목이나 본문이 있으면 덮어쓰기 전에 묻는다', () => {
    expect(willOverwrite(draft())).toBe(false)
    expect(willOverwrite(draft({ tags: ['BFS'] }))).toBe(false)
    expect(willOverwrite(draft({ body: '내용' }))).toBe(true)
  })
})

describe('태그 추천', () => {
  it('이미 넣은 태그는 추천에서 뺀다 (대소문자 무시)', () => {
    expect(newSuggestions(['BFS'], ['bfs', '그래프'])).toEqual(['그래프'])
  })

  it('글이 너무 짧으면 추천하지 않는다', () => {
    expect(canSuggestTags(draft({ title: 'BFS' }))).toBe(false)
    expect(canSuggestTags(draft({ title: 'BFS 풀이', body: '정리했다' }))).toBe(true)
  })
})

describe('aiFailure', () => {
  it('한도 초과를 알려 준다', () => {
    expect(aiFailure({ code: 'POST_AI_LIMIT', message: '하루 10번' })).toEqual({
      message: '하루 10번',
      limitReached: true,
    })
    expect(aiFailure({}).limitReached).toBe(false)
  })
})
