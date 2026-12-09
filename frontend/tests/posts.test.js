import { describe, expect, it } from 'vitest'

import {
  addTag,
  authorName,
  categoryLabel,
  createPostDraft,
  isPostDraftDirty,
  normalizeTag,
  parseListQuery,
  TAGS_MAX,
  toListParams,
  toListQuery,
  toPostPayload,
  validatePostDraft,
} from '@/utils/posts'

describe('목록 조건', () => {
  it('주소 쿼리를 읽고 잘못된 값은 기본값으로 둔다', () => {
    expect(parseListQuery({})).toEqual({
      category: '',
      tag: '',
      q: '',
      ordering: '-published_at',
      drafts: false,
      page: 1,
    })
    expect(
      parseListQuery({ category: 'nope', ordering: 'title', page: '-3', tag: ' DP ', drafts: '1' }),
    ).toMatchObject({ category: '', ordering: '-published_at', page: 1, tag: 'DP', drafts: true })
    expect(parseListQuery({ category: ['interview', 'tech'], page: '2' })).toMatchObject({
      category: 'interview',
      page: 2,
    })
  })

  it('기본값은 주소에서 빼고, 다시 읽으면 같은 조건이 된다', () => {
    const filters = parseListQuery({ category: 'tech', ordering: '-like_count', page: '3' })

    expect(toListQuery(parseListQuery({}))).toEqual({})
    expect(toListQuery(filters)).toEqual({ category: 'tech', ordering: '-like_count', page: '3' })
    expect(parseListQuery(toListQuery(filters))).toEqual(filters)
  })

  it('임시 저장 글은 status=draft로 묻고 정렬을 보내지 않는다', () => {
    const drafts = toListParams(parseListQuery({ drafts: '1', ordering: '-like_count' }))

    expect(drafts).toEqual({ page: 1, page_size: 20, status: 'draft' })
    expect(toListParams(parseListQuery({ q: '그리디' }))).toEqual({
      page: 1,
      page_size: 20,
      ordering: '-published_at',
      q: '그리디',
    })
  })
})

describe('태그', () => {
  it('앞의 #과 공백을 뺀다', () => {
    expect(normalizeTag('  ##DP ')).toBe('DP')
  })

  it('빈 태그와 같은 태그(대소문자 무시)는 더하지 않는다', () => {
    expect(addTag(['DP'], 'dp')).toEqual(['DP'])
    expect(addTag(['DP'], ' # ')).toEqual(['DP'])
    expect(addTag(['DP'], '#그리디')).toEqual(['DP', '그리디'])
  })
})

describe('편집 값', () => {
  it('새 글과 기존 글의 초기값', () => {
    expect(createPostDraft()).toEqual({ category: '', title: '', body: '', tags: [] })
    const post = { category: 'tech', title: 'T', body: 'B', tags: ['a'], id: 1 }
    const draft = createPostDraft(post)

    expect(draft).toEqual({ category: 'tech', title: 'T', body: 'B', tags: ['a'] })
    draft.tags.push('b')
    expect(post.tags).toEqual(['a'])
  })

  it('종류 · 제목이 없거나 태그가 많으면 막는다', () => {
    expect(validatePostDraft(createPostDraft())).toEqual({
      category: '종류를 골라 주세요.',
      title: '제목을 입력해 주세요.',
    })
    const tags = Array.from({ length: TAGS_MAX + 1 }, (_, index) => `t${index}`)

    expect(validatePostDraft({ category: 'tech', title: ' x ', body: '', tags })).toHaveProperty(
      'tags',
    )
    expect(validatePostDraft({ category: 'tech', title: 'x', body: '', tags: [] })).toEqual({})
  })

  it('저장 본문은 제목 앞뒤 공백을 빼고 상태를 붙인다', () => {
    const draft = { category: 'etc', title: ' 제목 ', body: ' 본문 ', tags: ['a'] }

    expect(toPostPayload(draft, 'draft')).toEqual({
      category: 'etc',
      title: '제목',
      body: ' 본문 ',
      tags: ['a'],
      status: 'draft',
    })
  })

  it('바뀐 값이 있는지 본다', () => {
    const original = createPostDraft()

    expect(isPostDraftDirty(createPostDraft(), original)).toBe(false)
    expect(isPostDraftDirty({ ...original, title: 'a' }, original)).toBe(true)
  })
})

describe('표시', () => {
  it('종류 이름과 탈퇴한 작성자', () => {
    expect(categoryLabel('coding_test')).toBe('코테')
    expect(categoryLabel('unknown')).toBe('unknown')
    expect(authorName({ name: '수정' })).toBe('수정')
    expect(authorName(null)).toBe('탈퇴한 사용자')
  })
})
