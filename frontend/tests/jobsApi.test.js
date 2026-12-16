import { beforeEach, describe, expect, it, vi } from 'vitest'
import client from '@/api/client'
import {
  fetchJobPostings,
  fetchJobPosting,
  fetchJobRecommendations,
  fetchJobScraps,
  createJobScrap,
  deleteJobScrap,
  updateJobScrapMemo,
} from '@/api/jobs'

vi.mock('@/api/client', () => ({
  default: {
    get: vi.fn(),
    post: vi.fn(),
    delete: vi.fn(),
    patch: vi.fn(),
  },
}))

describe('채용 공고 HTTP API 계약', () => {
  beforeEach(() => {
    vi.resetAllMocks()
  })

  it('전체 공고 조회 경로와 요청 조건을 전달한다', () => {
    const params = {
      page: 1,
      ordering: 'latest',
      skills: 'python,kafka',
      isClosed: false,
    }
    const signal = new AbortController().signal

    fetchJobPostings(params, { signal })

    expect(client.get).toHaveBeenCalledExactlyOnceWith('/jobs/', {
      params,
      signal,
    })
  })

  it('상세 조회 경로와 요청 취소 Signal을 전달한다', () => {
    const signal = new AbortController().signal

    fetchJobPosting(42, { signal })

    expect(client.get).toHaveBeenCalledExactlyOnceWith('/jobs/42/', {
      signal,
    })
  })

  it('추천 공고의 표준 API 경로를 사용한다', () => {
    const params = { ordering: 'match', isClosed: false }
    const signal = new AbortController().signal

    fetchJobRecommendations(params, { signal })

    expect(client.get).toHaveBeenCalledExactlyOnceWith('/jobs/recommended/', { params, signal })
  })

  it('스크랩 목록의 표준 API 경로를 사용한다', () => {
    const params = { page: 1, ordering: 'deadline_at' }
    const signal = new AbortController().signal

    fetchJobScraps(params, { signal })

    expect(client.get).toHaveBeenCalledExactlyOnceWith('/users/me/scraps/', { params, signal })
  })

  it('스크랩 등록은 POST 요청을 사용한다', () => {
    createJobScrap(42)

    expect(client.post).toHaveBeenCalledExactlyOnceWith('/jobs/42/scrap/')
  })

  it('스크랩 해제는 DELETE 요청을 사용한다', () => {
    deleteJobScrap(42)

    expect(client.delete).toHaveBeenCalledExactlyOnceWith('/jobs/42/scrap/')
  })

  it('스크랩 메모 수정은 PATCH 요청을 사용한다', () => {
    updateJobScrapMemo(42, '지원 예정')

    expect(client.patch).toHaveBeenCalledExactlyOnceWith('/jobs/42/scrap/', { memo: '지원 예정' })
  })

  it('메모 삭제를 위한 빈 문자열을 유지한다', () => {
    updateJobScrapMemo(42, '')

    expect(client.patch).toHaveBeenCalledExactlyOnceWith('/jobs/42/scrap/', { memo: '' })
  })

  it('HTTP Client 응답을 호출자에게 반환한다', async () => {
    const result = { results: [{ id: 1 }], count: 1 }

    client.get.mockResolvedValueOnce(result)

    await expect(fetchJobPostings()).resolves.toEqual(result)
  })

  it('HTTP Client 오류를 호출자에게 전달한다', async () => {
    const error = new Error('요청 실패')

    client.get.mockRejectedValueOnce(error)

    await expect(fetchJobPostings()).rejects.toBe(error)
  })
})
