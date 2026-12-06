import { describe, expect, it } from 'vitest'

import { adminRoleBadge, adminRoleLabel } from '@/utils/adminRole'

describe('관리자 역할 배지', () => {
  it('루트는 루트 관리자', () => {
    const user = { role: 'root', class: null }

    expect(adminRoleLabel(user)).toBe('루트 관리자')
  })

  it('반장은 맡은 반 이름을 붙인다', () => {
    const user = { role: 'leader', class: { id: 1, name: '16기 대전 5반' } }

    expect(adminRoleLabel(user)).toBe('16기 대전 5반 반장')
  })

  it('반 정보가 없는 반장은 반장만', () => {
    const user = { role: 'leader', class: null }

    expect(adminRoleLabel(user)).toBe('반장')
  })

  it.each([[{ role: 'member', class: { id: 1, name: '16기 대전 5반' } }], [null], [undefined]])(
    '관리자가 아니면 빈 문자열 (%o)',
    (user) => {
      expect(adminRoleLabel(user)).toBe('')
    },
  )
})

describe('관리자 역할 배지 색', () => {
  it('루트는 피치', () => {
    expect(adminRoleBadge({ role: 'root', class: null })).toBe('missing')
  })

  it('반장은 초록', () => {
    expect(adminRoleBadge({ role: 'leader', class: null })).toBe('green')
  })
})
