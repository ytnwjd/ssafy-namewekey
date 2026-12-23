import { beforeEach, describe, expect, it, vi } from 'vitest'

vi.mock('@/api/client', () => ({ default: { get: vi.fn(), post: vi.fn() } }))

import client from '@/api/client'
import { PREP_PLAN_TIMEOUT_MS, addPrepPlanToWiki, generatePrepPlan } from '@/api/prepPlan'

beforeEach(() => {
  vi.clearAllMocks()
})

describe('prepPlan API', () => {
  it('플랜 생성은 긴 타임아웃으로 보낸다', () => {
    generatePrepPlan(12)

    expect(client.post).toHaveBeenCalledWith('/jobs/12/prep-plan/', null, {
      timeout: PREP_PLAN_TIMEOUT_MS,
    })
  })

  it('숫자 문자열 id도 받고, 위키 추가는 같은 기준의 주소를 쓴다', () => {
    const steps = [{ skill: 'docker', tasks: 'Compose', weeks: 1 }]

    addPrepPlanToWiki('12', steps)

    expect(client.post).toHaveBeenCalledWith('/jobs/12/prep-plan/wiki/', { steps })
  })

  it.each([undefined, null, '', 'abc', '1/2', -1])('잘못된 id(%s)는 요청 전에 실패한다', (id) => {
    expect(() => generatePrepPlan(id)).toThrow(TypeError)
    expect(() => addPrepPlanToWiki(id, [])).toThrow(TypeError)
    expect(client.post).not.toHaveBeenCalled()
  })
})
