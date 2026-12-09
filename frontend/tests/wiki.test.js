import { describe, expect, it } from 'vitest'

import { buildToc, editorName, initialOf, myWikiLocation, sectionAnchor } from '@/utils/wiki'

describe('내 위키로 가기', () => {
  it('내 위키가 있으면 그 문서로 간다', () => {
    expect(myWikiLocation({ wikiDocumentId: 3 })).toEqual({
      name: 'wiki-document',
      params: { id: '3' },
    })
  })

  it.each([[null], [{ wikiDocumentId: null }], [{}]])('위키가 없으면 null (%o)', (user) => {
    expect(myWikiLocation(user)).toBeNull()
  })
})

describe('목차', () => {
  it('상위 섹션 아래에 하위 섹션 번호를 이어 붙인다', () => {
    const sections = [
      { id: 1, heading: '프로필', children: [] },
      {
        id: 2,
        heading: '취준 현황',
        children: [
          { id: 5, heading: '코테 준비' },
          { id: 6, heading: '면접 준비' },
        ],
      },
      { id: 3, heading: '어록' },
    ]

    expect(buildToc(sections)).toEqual([
      { id: 1, number: '1', heading: '프로필', depth: 0 },
      { id: 2, number: '2', heading: '취준 현황', depth: 0 },
      { id: 5, number: '2.1', heading: '코테 준비', depth: 1 },
      { id: 6, number: '2.2', heading: '면접 준비', depth: 1 },
      { id: 3, number: '3', heading: '어록', depth: 0 },
    ])
  })

  it('섹션이 없으면 빈 목차', () => {
    expect(buildToc()).toEqual([])
  })

  it('섹션 주소 조각', () => {
    expect(sectionAnchor(12)).toBe('section-12')
  })
})

describe('프로필 헤더 글자', () => {
  it.each([
    [null, ''],
    [{ editor: { id: 1, name: '김싸피' } }, '김싸피'],
    [{ editor: null }, '탈퇴한 사용자'],
  ])('마지막 수정자 %o → %s', (lastEdit, expected) => {
    expect(editorName(lastEdit)).toBe(expected)
  })

  it.each([
    ['김싸피', '김'],
    ['  ', '?'],
    [undefined, '?'],
  ])('첫 글자 %s → %s', (name, expected) => {
    expect(initialOf(name)).toBe(expected)
  })
})
