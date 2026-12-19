import { describe, expect, it } from 'vitest'

import {
  appendChild,
  canAddSubsection,
  canManageSubsection,
  moveId,
  removeChild,
  replaceRevision,
  setChildren,
  SUBSECTION_LIMIT,
} from '@/utils/wiki'

const jobStatus = (children = [], extra = {}) => ({
  id: 2,
  templateKey: 'job_status',
  isHidden: false,
  canAddChild: true,
  children,
  ...extra,
})

describe('하위 섹션 추가 가능 여부', () => {
  it('서버가 추가할 수 있다고 한 섹션 아래에 추가할 수 있다', () => {
    expect(canAddSubsection(jobStatus())).toBe(true)
    // 기업 위키는 누구나, 기본 섹션 어디에나
    expect(canAddSubsection(jobStatus([], { templateKey: 'talent' }))).toBe(true)
  })

  it('서버가 막은 섹션 · 숨긴 섹션은 못 한다', () => {
    expect(canAddSubsection(jobStatus([], { canAddChild: false }))).toBe(false)
    expect(canAddSubsection(jobStatus([], { canAddChild: undefined }))).toBe(false)
    expect(canAddSubsection(jobStatus([], { isHidden: true }))).toBe(false)
  })

  it('최대 개수에 닿으면 못 한다', () => {
    const full = Array.from({ length: SUBSECTION_LIMIT }, (_, id) => ({ id }))

    expect(canAddSubsection(jobStatus(full))).toBe(false)
  })
})

describe('하위 섹션 관리 가능 여부', () => {
  it('관리 권한(개인 위키 주인 · 기업 위키 루트)이 있고, 추가한 숨기지 않은 섹션만', () => {
    expect(canManageSubsection({ templateKey: '', isHidden: false }, true)).toBe(true)
    expect(canManageSubsection({ templateKey: '', isHidden: false }, false)).toBe(false)
    expect(canManageSubsection({ templateKey: 'job_status', isHidden: false }, true)).toBe(false)
    expect(canManageSubsection({ templateKey: '', isHidden: true }, true)).toBe(false)
  })
})

describe('순서 옮기기', () => {
  it('위 · 아래로 한 칸 바꾼다', () => {
    expect(moveId([1, 2, 3], 1, -1)).toEqual([2, 1, 3])
    expect(moveId([1, 2, 3], 1, 1)).toEqual([1, 3, 2])
  })

  it('끝을 넘으면 null', () => {
    expect(moveId([1, 2, 3], 0, -1)).toBeNull()
    expect(moveId([1, 2, 3], 2, 1)).toBeNull()
  })

  it('원래 목록은 그대로 둔다', () => {
    const ids = [1, 2]
    moveId(ids, 0, 1)

    expect(ids).toEqual([1, 2])
  })
})

describe('섹션 목록 바꾸기', () => {
  const sections = () => [{ id: 1, children: [] }, jobStatus([{ id: 10 }, { id: 11 }])]

  it('하위 섹션을 맨 뒤에 붙인다', () => {
    expect(appendChild(sections(), 2, { id: 12 })[1].children.map((c) => c.id)).toEqual([
      10, 11, 12,
    ])
  })

  it('하위 섹션 목록을 통째로 바꾼다', () => {
    expect(setChildren(sections(), 2, [{ id: 11 }, { id: 10 }])[1].children).toEqual([
      { id: 11 },
      { id: 10 },
    ])
  })

  it('하위 섹션 하나를 뺀다', () => {
    const next = removeChild(sections(), 10)

    expect(next[1].children).toEqual([{ id: 11 }])
    expect(next[0]).toEqual({ id: 1, children: [] })
  })

  it('이력 한 줄을 바꾼다', () => {
    const rows = [{ id: 1 }, { id: 2, isHidden: false }]

    expect(replaceRevision(rows, { id: 2, isHidden: true })).toEqual([
      { id: 1 },
      { id: 2, isHidden: true },
    ])
  })
})
