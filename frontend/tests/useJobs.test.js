import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { effectScope } from 'vue'
import * as api from '@/api/jobs'
import { PAGE_SIZE, useJobs } from '@/composables/useJobs'

vi.mock('@/api/jobs', () => ({
  fetchJobPostings: vi.fn(),
  fetchJobRecommendations: vi.fn(),
  fetchJobScraps: vi.fn(),
  createJobScrap: vi.fn(),
  deleteJobScrap: vi.fn(),
  updateJobScrapMemo: vi.fn(),
}))

function response(results = [], count = results.length) {
  return { results, count }
}

function deferred() {
  let resolve
  let reject

  const promise = new Promise((res, rej) => {
    resolve = res
    reject = rej
  })

  return { promise, resolve, reject }
}

describe('useJobs API 계약 및 상태 관리', () => {
  let scope
  let jobs

  beforeEach(() => {
    vi.resetAllMocks()

    api.fetchJobPostings.mockResolvedValue(response())
    api.fetchJobRecommendations.mockResolvedValue(response())
    api.fetchJobScraps.mockResolvedValue(response())
    api.createJobScrap.mockResolvedValue({})
    api.deleteJobScrap.mockResolvedValue(null)
    api.updateJobScrapMemo.mockResolvedValue({})

    scope = effectScope()
    jobs = scope.run(() => useJobs())
  })

  afterEach(() => {
    scope.stop()
  })

  it('기본 상태와 페이지 크기가 올바르다', () => {
    expect(PAGE_SIZE).toBe(20)
    expect(jobs.activeTab.value).toBe('all')
    expect(jobs.page.value).toBe(1)
    expect(jobs.items.value).toEqual([])
    expect(jobs.count.value).toBe(0)
    expect(jobs.isLoading.value).toBe(false)
    expect(jobs.error.value).toBeNull()
    expect(jobs.filters.value.ordering).toBe('latest')
    expect(jobs.filters.value.isClosed).toBe(false)
  })

  it('전체 공고 기본 요청은 최신순과 모집 중 조건을 전달한다', async () => {
    await jobs.loadJobs()

    expect(api.fetchJobPostings).toHaveBeenCalledExactlyOnceWith(
      {
        page: 1,
        ordering: 'latest',
        isClosed: false,
      },
      { signal: expect.any(AbortSignal) },
    )
  })

  it('조회 결과와 전체 공고 수를 저장한다', async () => {
    api.fetchJobPostings.mockResolvedValueOnce(response([{ id: 1 }, { id: 2 }], 42))

    await jobs.loadJobs()

    expect(jobs.items.value).toEqual([{ id: 1 }, { id: 2 }])
    expect(jobs.count.value).toBe(42)
    expect(jobs.isLoading.value).toBe(false)
  })

  it('전체 검색 필터를 누락 없이 전달한다', async () => {
    const filters = {
      q: '데이터',
      location: '서울',
      careerType: 'new',
      jobRole: 'data',
      skills: 'python,kafka',
      isClosed: false,
      ordering: 'match',
    }

    jobs.filters.value = { ...jobs.filters.value, ...filters }
    await jobs.loadJobs()

    expect(api.fetchJobPostings).toHaveBeenLastCalledWith(
      { page: 1, ...filters },
      { signal: expect.any(AbortSignal) },
    )
  })

  it('빈 문자열과 null 및 undefined는 요청에서 제외한다', async () => {
    jobs.filters.value = {
      ...jobs.filters.value,
      q: '',
      location: null,
      skills: undefined,
    }
    await jobs.loadJobs()

    const [params] = api.fetchJobPostings.mock.lastCall

    expect(params).not.toHaveProperty('q')
    expect(params).not.toHaveProperty('location')
    expect(params).not.toHaveProperty('skills')
    expect(params.isClosed).toBe(false)
  })

  it.each(['latest', 'deadline', 'match'])('정렬 값 %s를 그대로 전달한다', async (ordering) => {
    jobs.filters.value.ordering = ordering
    await jobs.loadJobs()

    expect(api.fetchJobPostings.mock.lastCall[0].ordering).toBe(ordering)
  })

  it('마감 공고 필터 true를 전달한다', async () => {
    jobs.filters.value.isClosed = true
    await jobs.loadJobs()

    expect(api.fetchJobPostings.mock.lastCall[0].isClosed).toBe(true)
  })

  it('추천 탭은 추천 API를 호출한다', async () => {
    jobs.activeTab.value = 'recommended'
    await jobs.loadJobs()

    expect(api.fetchJobPostings).not.toHaveBeenCalled()
    expect(api.fetchJobRecommendations).toHaveBeenCalledExactlyOnceWith(
      {
        page: 1,
        ordering: 'match',
        isClosed: false,
      },
      { signal: expect.any(AbortSignal) },
    )
  })

  it('추천 탭은 검색 필터를 유지하고 정렬 및 마감 조건만 강제한다', async () => {
    jobs.filters.value = {
      ...jobs.filters.value,
      skills: 'python,kafka',
      location: '서울',
      ordering: 'deadline',
      isClosed: true,
    }
    await jobs.loadJobs()

    jobs.activeTab.value = 'recommended'
    await jobs.loadJobs()

    expect(api.fetchJobRecommendations.mock.lastCall[0]).toEqual({
      page: 1,
      skills: 'python,kafka',
      location: '서울',
      ordering: 'match',
      isClosed: false,
    })
  })

  it('전체 탭으로 돌아오면 기존 정렬과 마감 필터를 복원한다', async () => {
    jobs.filters.value = {
      ...jobs.filters.value,
      ordering: 'deadline',
      isClosed: true,
    }
    await jobs.loadJobs()

    jobs.activeTab.value = 'recommended'
    await jobs.loadJobs()
    jobs.activeTab.value = 'all'
    await jobs.loadJobs()

    expect(api.fetchJobPostings.mock.lastCall[0]).toEqual({
      page: 1,
      ordering: 'deadline',
      isClosed: true,
    })
  })

  it('스크랩 탭은 검색 필터 없이 전용 API를 호출한다', async () => {
    jobs.filters.value = {
      ...jobs.filters.value,
      q: '검색어',
      skills: 'python',
      isClosed: true,
    }
    await jobs.loadJobs()

    jobs.activeTab.value = 'scraps'
    await jobs.loadJobs()

    expect(api.fetchJobScraps).toHaveBeenCalledExactlyOnceWith(
      {
        page: 1,
        ordering: '-created_at',
      },
      { signal: expect.any(AbortSignal) },
    )
  })

  it('페이지 이동 시 요청 페이지를 전달한다', async () => {
    jobs.page.value = 4
    await jobs.loadJobs()

    expect(jobs.page.value).toBe(4)
    expect(api.fetchJobPostings.mock.lastCall[0].page).toBe(4)
  })

  it('존재하지 않는 페이지의 404는 첫 페이지로 복구한다', async () => {
    api.fetchJobPostings
      .mockRejectedValueOnce({ status: 404 })
      .mockResolvedValueOnce(response([{ id: 1 }]))

    jobs.page.value = 5
    await jobs.loadJobs()

    expect(jobs.page.value).toBe(1)
    expect(api.fetchJobPostings).toHaveBeenCalledTimes(2)
    expect(api.fetchJobPostings.mock.lastCall[0].page).toBe(1)
    expect(jobs.items.value).toEqual([{ id: 1 }])
    expect(jobs.error.value).toBeNull()
    expect(jobs.isLoading.value).toBe(false)
  })

  it('URL 기반 페이지 복구는 자체 재요청 없이 콜백에 위임한다', async () => {
    const onInvalidPage = vi.fn().mockResolvedValue(undefined)
    const routedJobs = scope.run(() => useJobs({ onInvalidPage }))

    api.fetchJobPostings.mockRejectedValueOnce({ status: 404 })

    routedJobs.page.value = 5
    await routedJobs.loadJobs()

    expect(onInvalidPage).toHaveBeenCalledTimes(1)
    expect(api.fetchJobPostings).toHaveBeenCalledTimes(1)
    expect(routedJobs.page.value).toBe(5)

    // URL watcher가 보정된 페이지를 적용하는 상황
    routedJobs.page.value = 1
    api.fetchJobPostings.mockResolvedValueOnce(response([{ id: 1 }]))

    await routedJobs.loadJobs()

    expect(api.fetchJobPostings.mock.calls.map(([params]) => params.page)).toEqual([5, 1])
    expect(routedJobs.items.value).toEqual([{ id: 1 }])
    expect(routedJobs.error.value).toBeNull()
  })

  it('첫 페이지의 404는 페이지 복구를 반복하지 않는다', async () => {
    const onInvalidPage = vi.fn()
    const routedJobs = scope.run(() => useJobs({ onInvalidPage }))
    const error = { status: 404 }

    api.fetchJobPostings.mockRejectedValueOnce(error)

    await routedJobs.loadJobs()

    expect(onInvalidPage).not.toHaveBeenCalled()
    expect(api.fetchJobPostings).toHaveBeenCalledTimes(1)
    expect(routedJobs.error.value).toEqual(error)
    expect(routedJobs.isLoading.value).toBe(false)
  })

  it('스크랩 해제 후 페이지가 사라지면 URL 복구에 위임한다', async () => {
    const onInvalidPage = vi.fn().mockResolvedValue(undefined)
    const routedJobs = scope.run(() => useJobs({ onInvalidPage }))

    routedJobs.activeTab.value = 'scraps'
    routedJobs.page.value = 3

    api.fetchJobScraps.mockRejectedValueOnce({ status: 404 })

    await routedJobs.toggleScrap({ id: 1, isScrapped: true })

    expect(api.deleteJobScrap).toHaveBeenCalledExactlyOnceWith(1)
    expect(onInvalidPage).toHaveBeenCalledTimes(1)
    expect(api.fetchJobScraps).toHaveBeenCalledTimes(1)

    routedJobs.page.value = 1
    await routedJobs.loadJobs()

    expect(api.fetchJobScraps.mock.calls.map(([params]) => params.page)).toEqual([3, 1])
  })

  it('요청 중 로딩 상태를 유지하고 완료 후 해제한다', async () => {
    const pending = deferred()
    api.fetchJobPostings.mockReturnValueOnce(pending.promise)

    const request = jobs.loadJobs()

    expect(jobs.isLoading.value).toBe(true)

    pending.resolve(response())
    await request

    expect(jobs.isLoading.value).toBe(false)
  })

  it('새로운 조회 요청은 이전 요청을 취소한다', async () => {
    const first = deferred()
    api.fetchJobPostings.mockReturnValueOnce(first.promise)

    const oldRequest = jobs.loadJobs()
    const oldSignal = api.fetchJobPostings.mock.lastCall[1].signal

    jobs.filters.value.q = '새로운 검색'
    await jobs.loadJobs()

    expect(oldSignal.aborted).toBe(true)

    first.resolve(response())
    await oldRequest
  })

  it('늦게 도착한 이전 응답은 최신 목록을 덮어쓰지 않는다', async () => {
    const first = deferred()
    const second = deferred()

    api.fetchJobPostings.mockReturnValueOnce(first.promise).mockReturnValueOnce(second.promise)

    const oldRequest = jobs.loadJobs()
    jobs.filters.value.q = '최신 검색'
    const newRequest = jobs.loadJobs()

    second.resolve(response([{ id: 2 }], 10))
    await newRequest

    first.resolve(response([{ id: 1 }], 99))
    await oldRequest

    expect(jobs.items.value).toEqual([{ id: 2 }])
    expect(jobs.count.value).toBe(10)
    expect(jobs.isLoading.value).toBe(false)
  })

  it('이전 요청의 완료는 현재 요청의 로딩 상태를 해제하지 않는다', async () => {
    const first = deferred()
    const second = deferred()

    api.fetchJobPostings.mockReturnValueOnce(first.promise).mockReturnValueOnce(second.promise)

    const oldRequest = jobs.loadJobs()
    const newRequest = jobs.loadJobs()

    first.resolve(response())
    await oldRequest

    expect(jobs.isLoading.value).toBe(true)

    second.resolve(response())
    await newRequest

    expect(jobs.isLoading.value).toBe(false)
  })

  it('이전 요청의 오류는 최신 응답을 손상시키지 않는다', async () => {
    const first = deferred()
    api.fetchJobPostings.mockReturnValueOnce(first.promise)

    const oldRequest = jobs.loadJobs()

    api.fetchJobPostings.mockResolvedValueOnce(response([{ id: 2 }]))
    await jobs.loadJobs()

    first.reject({ status: 500 })
    await oldRequest

    expect(jobs.items.value).toEqual([{ id: 2 }])
    expect(jobs.error.value).toBeNull()
  })

  it('취소된 요청은 사용자 오류로 기록하지 않는다', async () => {
    api.fetchJobPostings.mockRejectedValueOnce({
      code: 'REQUEST_CANCELED',
    })

    await jobs.loadJobs()

    expect(jobs.error.value).toBeNull()
    expect(jobs.isLoading.value).toBe(false)
  })

  it('조회 실패 시 오류를 저장하고 목록을 초기화한다', async () => {
    api.fetchJobPostings.mockResolvedValueOnce(response([{ id: 1 }]))
    await jobs.loadJobs()

    const error = { status: 500, message: '조회 실패' }
    api.fetchJobPostings.mockRejectedValueOnce(error)

    await jobs.loadJobs()

    expect(jobs.items.value).toEqual([])
    expect(jobs.count.value).toBe(0)
    expect(jobs.error.value).toEqual(error)
    expect(jobs.isLoading.value).toBe(false)
  })

  it('재조회에 성공하면 이전 오류를 초기화한다', async () => {
    api.fetchJobPostings.mockRejectedValueOnce({ status: 500 })
    await jobs.loadJobs()

    expect(jobs.error.value).not.toBeNull()

    await jobs.loadJobs()

    expect(jobs.error.value).toBeNull()
  })

  it('Scope 종료 시 진행 중인 요청을 취소한다', async () => {
    const pending = deferred()
    api.fetchJobPostings.mockReturnValueOnce(pending.promise)

    const request = jobs.loadJobs()
    const signal = api.fetchJobPostings.mock.lastCall[1].signal

    scope.stop()

    expect(signal.aborted).toBe(true)

    pending.resolve(response([{ id: 1 }]))
    await request

    expect(jobs.items.value).toEqual([])
  })

  it('Scope 종료 이후에는 신규 요청을 실행하지 않는다', async () => {
    scope.stop()

    await jobs.loadJobs()

    expect(api.fetchJobPostings).not.toHaveBeenCalled()
  })

  it('스크랩 등록 후 현재 목록을 다시 조회한다', async () => {
    await jobs.toggleScrap({ id: 1, isScrapped: false })

    expect(api.createJobScrap).toHaveBeenCalledExactlyOnceWith(1)
    expect(api.deleteJobScrap).not.toHaveBeenCalled()
    expect(api.fetchJobPostings).toHaveBeenCalledTimes(1)
    expect(jobs.isSubmitting.value).toBe(false)
  })

  it('스크랩 해제 후 현재 목록을 다시 조회한다', async () => {
    jobs.activeTab.value = 'scraps'
    await jobs.loadJobs()
    await jobs.toggleScrap({ id: 1, isScrapped: true })

    expect(api.deleteJobScrap).toHaveBeenCalledExactlyOnceWith(1)
    expect(api.createJobScrap).not.toHaveBeenCalled()
    expect(api.fetchJobScraps).toHaveBeenCalledTimes(2)
  })

  it('스크랩 메모 수정 후 목록을 다시 조회한다', async () => {
    await jobs.saveMemo(1, '지원 예정')

    expect(api.updateJobScrapMemo).toHaveBeenCalledExactlyOnceWith(1, '지원 예정')
    expect(api.fetchJobPostings).toHaveBeenCalledTimes(1)
    expect(jobs.isSubmitting.value).toBe(false)
  })

  it('스크랩 처리 중 중복 변경 요청을 방지한다', async () => {
    const pending = deferred()
    api.createJobScrap.mockReturnValueOnce(pending.promise)

    const request = jobs.toggleScrap({ id: 1, isScrapped: false })

    expect(jobs.isSubmitting.value).toBe(true)

    await jobs.toggleScrap({ id: 2, isScrapped: false })
    await jobs.saveMemo(1, '중복 요청')

    expect(api.createJobScrap).toHaveBeenCalledTimes(1)
    expect(api.updateJobScrapMemo).not.toHaveBeenCalled()

    pending.resolve({})
    await request

    expect(jobs.isSubmitting.value).toBe(false)
  })

  it('스크랩 등록 실패 시 제출 상태를 복구한다', async () => {
    api.createJobScrap.mockRejectedValueOnce(new Error('등록 실패'))

    await expect(jobs.toggleScrap({ id: 1, isScrapped: false })).rejects.toThrow('등록 실패')

    expect(jobs.isSubmitting.value).toBe(false)
    expect(api.fetchJobPostings).not.toHaveBeenCalled()
  })

  it('메모 수정 실패 시 제출 상태를 복구한다', async () => {
    api.updateJobScrapMemo.mockRejectedValueOnce(new Error('수정 실패'))

    await expect(jobs.saveMemo(1, '메모')).rejects.toThrow('수정 실패')

    expect(jobs.isSubmitting.value).toBe(false)
    expect(api.fetchJobPostings).not.toHaveBeenCalled()
  })
})
