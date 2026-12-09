import { describe, expect, it } from 'vitest'

import {
  canEditNotice,
  changedNoticeFields,
  createNoticeDraft,
  NOTICE_TITLE_MAX,
  noticeScope,
  noticeTitleError,
} from '@/utils/noticeAdmin'

const root = { role: 'root', class: null }
const leader = { role: 'leader', class: { id: 1, name: '1반' } }
const globalNotice = { id: 1, class: null, title: '전체', body: '', isPinned: false }
const myNotice = { id: 2, class: { id: 1, name: '1반' }, title: '우리', body: 'b', isPinned: true }
const otherNotice = { id: 3, class: { id: 2, name: '2반' }, title: '남', body: '', isPinned: false }

describe('공지 권한', () => {
  it('루트는 모두, 반장은 자기 반 공지만 고친다', () => {
    expect([globalNotice, myNotice, otherNotice].map((n) => canEditNotice(n, root))).toEqual([
      true,
      true,
      true,
    ])
    expect([globalNotice, myNotice, otherNotice].map((n) => canEditNotice(n, leader))).toEqual([
      false,
      true,
      false,
    ])
  })

  it('범위 이름', () => {
    expect(noticeScope(globalNotice)).toBe('모든 반')
    expect(noticeScope(myNotice)).toBe('1반')
  })
})

describe('공지 편집', () => {
  it('새 공지와 기존 공지의 초기값', () => {
    expect(createNoticeDraft()).toEqual({ title: '', body: '', isPinned: false, classId: null })
    expect(createNoticeDraft(myNotice)).toEqual({
      title: '우리',
      body: 'b',
      isPinned: true,
      classId: 1,
    })
  })

  it('제목이 없거나 길면 막는다', () => {
    expect(noticeTitleError('  ')).toBe('제목을 입력해 주세요.')
    expect(noticeTitleError('x'.repeat(NOTICE_TITLE_MAX + 1))).toContain('150자')
    expect(noticeTitleError(' 공지 ')).toBe('')
  })

  it('바뀐 값만 보내고, 없으면 null', () => {
    expect(changedNoticeFields(myNotice, createNoticeDraft(myNotice))).toBeNull()
    expect(
      changedNoticeFields(myNotice, {
        ...createNoticeDraft(myNotice),
        title: ' 새 제목 ',
        isPinned: false,
      }),
    ).toEqual({ title: '새 제목', isPinned: false })
  })
})
