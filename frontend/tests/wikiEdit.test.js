import { describe, expect, it } from 'vitest'

import {
  afterEditLocation,
  bannedLines,
  bannedNotice,
  conflictMessage,
  editNav,
  findSectionIn,
  markBanned,
  sectionEditLocation,
} from '@/utils/wikiEdit'

const sections = [
  { id: 1, heading: '개요', editScope: 'class', canEdit: true, children: [] },
  {
    id: 2,
    heading: '취준 현황',
    editScope: 'owner',
    canEdit: false,
    children: [{ id: 5, heading: 'Java', editScope: 'owner', canEdit: true, isHidden: true }],
  },
]

describe('편집 화면 주소', () => {
  it('섹션 편집 화면과 돌아갈 곳 (기업 위키는 기업 상세)', () => {
    expect(sectionEditLocation(3, 7)).toEqual({
      name: 'wiki-section-edit',
      params: { id: '3', sectionId: '7' },
    })
    expect(afterEditLocation({ id: 3, docType: 'personal' }, 7)).toEqual({
      name: 'wiki-document',
      params: { id: '3' },
      hash: '#section-7',
    })
    expect(afterEditLocation({ id: 3, docType: 'company', company: { id: 9 } }, 7)).toEqual({
      name: 'company-detail',
      params: { id: '9' },
      hash: '#section-7',
    })
    expect(afterEditLocation({ id: 3, docType: 'personal' }).hash).toBe('')
  })
})

describe('섹션 목록', () => {
  it('번호를 붙이고, 숨긴 섹션 · 권한 없는 섹션은 고칠 수 없게 둔다', () => {
    expect(editNav(sections)).toEqual([
      { id: 1, number: '1', heading: '개요', depth: 0, editScope: 'class', canEdit: true },
      { id: 2, number: '2', heading: '취준 현황', depth: 0, editScope: 'owner', canEdit: false },
      { id: 5, number: '2.1', heading: 'Java', depth: 1, editScope: 'owner', canEdit: false },
    ])
  })

  it('상위 · 하위 섹션을 id로 찾는다', () => {
    expect(findSectionIn(sections, 5).heading).toBe('Java')
    expect(findSectionIn(sections, 99)).toBeNull()
    expect(findSectionIn(undefined, 1)).toBeNull()
  })
})

describe('금칙어 안내', () => {
  it('대소문자 · 공백을 무시하고 든 줄을 찾는다', () => {
    expect(bannedLines('첫 줄\n바 보 같은\n셋째 BABO\n바보', '바보')).toEqual([2, 4])
    expect(bannedLines('Babo', 'babo')).toEqual([1])
    expect(bannedLines('본문', '')).toEqual([])
  })

  it('본문 줄 · 섹션 제목 · 편집 요약 중 어디인지 알려 준다', () => {
    expect(bannedNotice('바보', { body: '안녕\n바보' }).detail).toBe(
      '2번째 줄의 "바보"이(가) 금칙어예요. 고친 뒤 다시 저장해 주세요.',
    )
    expect(bannedNotice('바보', { body: '', heading: '바보 섹션' }).detail).toContain('섹션 제목의')
    expect(bannedNotice('바보', { body: '', heading: '', summary: '바보' }).detail).toContain(
      '편집 요약의',
    )
  })

  it('미리보기 HTML의 글자 부분만 강조한다', () => {
    expect(markBanned('<p title="바보">바 보 Babo</p>', '바보')).toBe(
      '<p title="바보"><mark class="banned">바 보</mark> Babo</p>',
    )
    expect(markBanned('<li>BABO</li>', 'babo')).toBe('<li><mark class="banned">BABO</mark></li>')
    expect(markBanned('<p>그대로</p>', '')).toBe('<p>그대로</p>')
  })
})

describe('편집 충돌 안내', () => {
  it('마지막으로 저장한 사람 이름을 넣는다', () => {
    expect(conflictMessage({ lastEditedBy: { id: 2, name: '이유진' } })).toBe(
      '이유진 님이 방금 이 섹션을 저장했어요. 그대로 저장하면 이유진 님 수정이 덮어써져요.',
    )
    expect(conflictMessage({ lastEditedBy: null })).toContain('다른 사람이')
  })
})
