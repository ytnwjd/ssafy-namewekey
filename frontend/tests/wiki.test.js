import { describe, expect, it } from 'vitest'

import {
  buildToc,
  createDraft,
  editorName,
  headingError,
  initialOf,
  isDraftDirty,
  isOtherDocument,
  keepMineOver,
  myWikiLocation,
  replaceSection,
  sectionAnchor,
  toSectionPayload,
} from '@/utils/wiki'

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

describe('섹션 편집', () => {
  const section = { id: 1, heading: '어록', body: '명언', editScope: 'class', version: 3 }
  // 편집을 시작한 draft에 바꾼 값만 덮어쓴다
  const draftWith = (changes = {}) => ({ ...createDraft(section), ...changes })

  it('편집을 시작할 때 서버 값을 그대로 쓴다', () => {
    expect(createDraft(section)).toEqual({
      heading: '어록',
      body: '명언',
      summary: '',
      editScope: 'class',
      baseEditScope: 'class',
      version: 3,
    })
  })

  it('숨긴 섹션처럼 본문이 null이면 빈 문자열', () => {
    expect(createDraft({ ...section, body: null }).body).toBe('')
  })

  it.each([
    [{}, false],
    [{ heading: '  어록 ' }, false],
    [{ summary: '요약만' }, false],
    [{ heading: '명언' }, true],
    [{ body: '명언!' }, true],
    [{ editScope: 'owner' }, true],
  ])('바뀐 것 %o → %s', (changes, expected) => {
    expect(isDraftDirty(draftWith(changes), section)).toBe(expected)
  })

  it('저장 본문은 제목 · 요약 앞뒤 공백을 지우고 본문은 그대로 둔다', () => {
    const draft = draftWith({ heading: ' 명언 ', body: '  코드', summary: ' 추가 ' })

    expect(toSectionPayload(draft)).toEqual({
      heading: '명언',
      body: '  코드',
      version: 3,
      summary: '추가',
    })
  })

  it('편집 권한은 바꿀 수 있는 사람만 보낸다', () => {
    const draft = draftWith({ editScope: 'owner' })

    expect(toSectionPayload(draft, { canChangeScope: true }).editScope).toBe('owner')
    expect(toSectionPayload(draft)).not.toHaveProperty('editScope')
  })

  it('편집 권한을 바꾸지 않았으면 보내지 않는다 (다른 탭의 권한을 되돌리지 않게)', () => {
    expect(toSectionPayload(draftWith(), { canChangeScope: true })).not.toHaveProperty('editScope')
  })

  it('권한을 바꿨다가 처음 값으로 되돌리면 보내지 않는다', () => {
    const draft = draftWith({ editScope: 'owner' })
    draft.editScope = 'class'

    expect(toSectionPayload(draft, { canChangeScope: true })).not.toHaveProperty('editScope')
  })

  it('내 내용 유지하기: version만 다르면 version만 최신으로 맞춘다', () => {
    const draft = draftWith({ body: '내 글' })

    const kept = keepMineOver(draft, { ...section, version: 4 })

    expect(kept).toEqual({ ...draft, version: 4 })
  })

  it('내 내용 유지하기: 권한을 안 바꿨으면 최신 권한을 따른다', () => {
    const draft = draftWith({ body: '내 글' })
    const latest = { ...section, editScope: 'owner', version: 5 }

    const kept = keepMineOver(draft, latest)

    expect(kept).toMatchObject({ body: '내 글', version: 5, editScope: 'owner' })
    expect(toSectionPayload(kept, { canChangeScope: true })).not.toHaveProperty('editScope')
  })

  it('내 내용 유지하기: 내가 바꾼 권한은 그대로 둔다', () => {
    const draft = draftWith({ editScope: 'owner' })
    const latest = { ...section, body: '남이 고침', version: 4 }

    const kept = keepMineOver(draft, latest)

    expect(kept).toMatchObject({ editScope: 'owner', baseEditScope: 'class', version: 4 })
    expect(toSectionPayload(kept, { canChangeScope: true }).editScope).toBe('owner')
  })

  it.each([
    ['', '제목을 입력하세요.'],
    ['   ', '제목을 입력하세요.'],
    ['가'.repeat(101), '제목은 100자까지 쓸 수 있어요.'],
    ['가'.repeat(100), ''],
  ])('제목 %s → %s', (heading, expected) => {
    expect(headingError(heading)).toBe(expected)
  })

  it('상위 섹션을 바꿔도 하위 섹션은 남는다', () => {
    const sections = [
      { id: 1, heading: '프로필', version: 1, children: [] },
      {
        id: 2,
        heading: '취준 현황',
        version: 1,
        children: [{ id: 5, heading: '코테', version: 1 }],
      },
    ]

    const parentSaved = replaceSection(sections, { id: 2, heading: '취준', version: 2 })
    expect(parentSaved[1]).toEqual({
      id: 2,
      heading: '취준',
      version: 2,
      children: [{ id: 5, heading: '코테', version: 1 }],
    })
    expect(parentSaved[0]).toBe(sections[0])

    const childSaved = replaceSection(sections, { id: 5, heading: '코딩 테스트', version: 2 })
    expect(childSaved[1].children).toEqual([{ id: 5, heading: '코딩 테스트', version: 2 }])
  })
})

describe('isOtherDocument', () => {
  it('문서 id가 바뀔 때만 다른 문서다', () => {
    expect(isOtherDocument({ params: { id: '2' } }, { params: { id: '1' } })).toBe(true)
    expect(isOtherDocument({ params: { id: '1' } }, { params: { id: '1' } })).toBe(false)
    expect(isOtherDocument({ params: { id: 1 } }, { params: { id: '1' } })).toBe(false)
  })
})
