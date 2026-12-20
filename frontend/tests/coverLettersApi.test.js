import { beforeEach, describe, expect, it, vi } from 'vitest'
import client from '@/api/client'
import { fetchCoverLetterMaterials, generateCoverLetter } from '@/api/coverLetters'

vi.mock('@/api/client', () => ({
  default: {
    get: vi.fn(),
    post: vi.fn(),
  },
}))

describe('AI 자소서 HTTP API 계약', () => {
  beforeEach(() => {
    vi.resetAllMocks()
  })

  it('재료 조회에 기업 번호와 취소 신호를 넘긴다', () => {
    const signal = new AbortController().signal

    fetchCoverLetterMaterials(3, { signal })

    expect(client.get).toHaveBeenCalledExactlyOnceWith('/cover-letters/materials/', {
      params: { companyId: 3 },
      signal,
    })
  })

  it('초안 생성에 취소 신호를 넘겨 기업을 옮기면 요청을 끊을 수 있다', () => {
    const signal = new AbortController().signal
    const payload = { companyId: 3, questions: [] }

    generateCoverLetter(payload, { signal })

    expect(client.post).toHaveBeenCalledExactlyOnceWith('/cover-letters/drafts/', payload, {
      signal,
    })
  })
})
