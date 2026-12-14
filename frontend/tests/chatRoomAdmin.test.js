import { describe, expect, it } from 'vitest'

import {
  changedRoomFields,
  createRoomDraft,
  isPickedCompany,
  roomCreatePayload,
  roomDraftErrors,
  roomTypeLabel,
} from '@/utils/chatRoomAdmin'

const room = {
  id: 3,
  class: { id: 1, name: '16기 대전 5반' },
  roomType: 'topic',
  name: '코테',
  description: '문제 풀이',
  company: null,
  isDefault: false,
}

describe('roomTypeLabel', () => {
  it('종류 이름을 돌려준다', () => {
    expect(roomTypeLabel('company')).toBe('기업방')
    expect(roomTypeLabel('all')).toBe('반 전체방')
  })
})

describe('createRoomDraft', () => {
  it('새 방은 주제방으로 시작한다', () => {
    expect(createRoomDraft()).toEqual({
      classId: null,
      roomType: 'topic',
      name: '',
      description: '',
      company: null,
      isDefault: false,
    })
  })

  it('고칠 방의 값을 채운다', () => {
    expect(createRoomDraft(room)).toMatchObject({ classId: 1, name: '코테' })
  })
})

describe('roomDraftErrors', () => {
  const draft = (extra) => ({ ...createRoomDraft(), name: '코테', ...extra })

  it('이름이 비었거나 너무 길면 막는다', () => {
    expect(roomDraftErrors(draft({ name: '  ' }), { isNew: true })).toHaveProperty('name')
    expect(roomDraftErrors(draft({ name: '가'.repeat(51) }), { isNew: true })).toHaveProperty(
      'name',
    )
  })

  it('루트가 새 방을 만들면 반을 골라야 한다', () => {
    expect(roomDraftErrors(draft(), { isNew: true, needsClass: true })).toHaveProperty('classId')
    expect(roomDraftErrors(draft({ classId: 1 }), { isNew: true, needsClass: true })).toEqual({})
  })

  it('기업방은 기업을 골라야 한다', () => {
    expect(roomDraftErrors(draft({ roomType: 'company' }), { isNew: true })).toHaveProperty(
      'company',
    )
  })

  it('기업 이름만 치고 목록에서 고르지 않으면 막는다', () => {
    const typed = draft({ roomType: 'company', company: '카카' })
    const picked = draft({ roomType: 'company', company: { id: 9, name: '카카오' } })

    expect(roomDraftErrors(typed, { isNew: true })).toHaveProperty('company')
    expect(roomDraftErrors(picked, { isNew: true })).toEqual({})
  })

  it('고칠 때는 이름만 본다', () => {
    expect(roomDraftErrors(draft({ roomType: 'company' }), { isNew: false })).toEqual({})
  })
})

describe('roomCreatePayload', () => {
  it('반은 루트만, 기업은 기업방만 보낸다', () => {
    const draft = {
      ...createRoomDraft(),
      classId: 2,
      name: ' 코테 ',
      company: { id: 9, name: '카카오' },
    }

    expect(roomCreatePayload(draft, { isRoot: false })).toEqual({
      classId: undefined,
      roomType: 'topic',
      name: '코테',
      description: '',
      companyId: null,
      isDefault: false,
    })
    expect(roomCreatePayload({ ...draft, roomType: 'company' }, { isRoot: true })).toMatchObject({
      classId: 2,
      companyId: 9,
    })
  })

  it('반 전체방은 항상 기본 방이다', () => {
    const draft = { ...createRoomDraft(), roomType: 'all', name: '전체' }

    expect(roomCreatePayload(draft, { isRoot: false }).isDefault).toBe(true)
  })
})

describe('changedRoomFields', () => {
  it('바뀐 이름 · 설명만 보낸다', () => {
    expect(changedRoomFields(room, { ...createRoomDraft(room), name: '코딩 테스트' })).toEqual({
      name: '코딩 테스트',
    })
  })

  it('바뀐 게 없으면 null', () => {
    expect(changedRoomFields(room, { ...createRoomDraft(room), name: ' 코테 ' })).toBeNull()
  })
})

describe('isPickedCompany', () => {
  it('id가 정수인 기업만 고른 것으로 본다', () => {
    expect(isPickedCompany({ id: 9, name: '카카오' })).toBe(true)
    expect(isPickedCompany('카카오')).toBe(false)
    expect(isPickedCompany({ id: '9' })).toBe(false)
    expect(isPickedCompany(null)).toBe(false)
  })

  it('고르지 않은 기업은 요청에 넣지 않는다', () => {
    const draft = { ...createRoomDraft(), roomType: 'company', name: '방', company: '카카' }

    expect(roomCreatePayload(draft, { isRoot: false }).companyId).toBeNull()
  })
})
