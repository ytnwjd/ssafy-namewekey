import { describe, expect, it, vi } from 'vitest'
import client from '@/api/client'
import { fetchRoleSkillDemand } from '@/api/trends'
import { roleSkillRate, formatRoleSkillRate } from '@/utils/roleSkillDemand'

vi.mock('@/api/client', () => ({
  default: {
    get: vi.fn(),
  },
}))

describe('fetchRoleSkillDemand', () => {
  it('requests the role skill demand endpoint', async () => {
    const signal = new AbortController().signal
    const response = { results: [] }

    client.get.mockResolvedValueOnce(response)

    expect(await fetchRoleSkillDemand(signal)).toEqual(response)

    expect(client.get).toHaveBeenCalledWith('/trends/jobs/role-skills/', {
      signal,
      timeout: 15_000,
    })
  })
})

describe('roleSkillRate', () => {
  it('calculates demand within a role', () => {
    expect(roleSkillRate(45, 100)).toBe(45)
    expect(roleSkillRate(0, 100)).toBe(0)
    expect(roleSkillRate(10, 10)).toBe(100)
  })

  it('does not divide by an empty market', () => {
    expect(roleSkillRate(0, 0)).toBeNull()
    expect(roleSkillRate(5, null)).toBeNull()
    expect(roleSkillRate(undefined, 10)).toBeNull()
    expect(roleSkillRate(-1, 10)).toBeNull()
  })

  it('formats percentages to one decimal place', () => {
    expect(formatRoleSkillRate(1, 3)).toBe('33.3%')
    expect(formatRoleSkillRate(0, 10)).toBe('0.0%')
    expect(formatRoleSkillRate(0, 0)).toBe('—')
  })
})
