import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { effectScope } from 'vue'
import { deleteJobScrap, updateJobScrapMemo } from '@/api/jobs'
import { useJobs } from '@/composables/useJobs'

vi.mock('@/api/jobs', () => ({
  fetchJobPostings: async () => ({ results: [], count: 0 }),
  fetchJobRecommendations: vi.fn(),
  fetchJobScraps: vi.fn(),
  createJobScrap: vi.fn(),
  deleteJobScrap: vi.fn(),
  updateJobScrapMemo: vi.fn(),
}))

describe('채용 공고 변경 결과', () => {
  let scope
  let scrap
  let memo

  beforeEach(() => {
    vi.resetAllMocks()
    scope = effectScope()
    const jobs = scope.run(useJobs)
    scrap = () => jobs.toggleScrap({ id: 1, isScrapped: true })
    memo = () => jobs.saveMemo(1, '지원 예정')
  })

  afterEach(() => scope.stop())

  it.each([
    ['스크랩 해제', deleteJobScrap],
    ['메모 저장', updateJobScrapMemo],
  ])('%s 중 건너뛴 요청과 완료한 요청을 구분한다', async (_label, api) => {
    const pending = Promise.withResolvers()
    api.mockReturnValueOnce(pending.promise)
    const request = api === deleteJobScrap ? scrap() : memo()

    expect(await scrap()).toBe(false)
    expect(await memo()).toBe(false)
    expect(api).toHaveBeenCalledTimes(1)
    expect(api === deleteJobScrap ? updateJobScrapMemo : deleteJobScrap).not.toHaveBeenCalled()

    pending.resolve()
    expect(await request).toBe(true)
  })
})
