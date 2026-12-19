import { describe, expect, it } from 'vitest'

import { canAssignLeader, countLeaders, isLeaderFull, leaderSummary } from '@/utils/classLeaders'

const member = (id, role = 'member') => ({ id, role })

describe('반장 지정', () => {
  it('반장 수를 센다', () => {
    expect(countLeaders([member(1, 'leader'), member(2), member(3, 'leader')])).toBe(2)
    expect(leaderSummary([member(1, 'leader'), member(2)])).toBe('반장 1 / 2명')
  })

  it('반장이 2명보다 적으면 구성원을 지정할 수 있다', () => {
    const members = [member(1, 'leader'), member(2)]

    expect(canAssignLeader(members[1], members)).toBe(true)
  })

  it('반장이 다 찼으면 지정할 수 없다', () => {
    const members = [member(1, 'leader'), member(2, 'leader'), member(3)]

    expect(canAssignLeader(members[2], members)).toBe(false)
  })

  it('이미 반장이면 지정 대상이 아니다', () => {
    const members = [member(1, 'leader')]

    expect(canAssignLeader(members[0], members)).toBe(false)
  })

  it('반장이 2명이어야 다 찼다고 본다', () => {
    expect(isLeaderFull([member(1, 'leader'), member(2, 'leader'), member(3)])).toBe(true)
    expect(isLeaderFull([member(1, 'leader'), member(2)])).toBe(false)
  })

  it('반장 1명뿐인 반은 지정할 사람이 없어도 다 찬 게 아니다', () => {
    const members = [member(1, 'leader')]

    expect(members.some((item) => canAssignLeader(item, members))).toBe(false)
    expect(isLeaderFull(members)).toBe(false)
  })
})
