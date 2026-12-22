import { beforeEach, describe, expect, it, vi } from 'vitest'

import client from '@/api/client'
import { fetchCompanyNews } from '@/api/companies'
import { appendNews, NEWS_PAGE_SIZE, newsCategoryChips, newsMeta } from '@/utils/companyNews'

vi.mock('@/api/client', () => ({
  default: { get: vi.fn() },
}))

describe('기업 뉴스 API', () => {
  beforeEach(() => {
    vi.resetAllMocks()
  })

  it('분류 · 페이지 · 취소 신호를 넘긴다', () => {
    const signal = new AbortController().signal

    fetchCompanyNews(3, { category: '채용', page: 2, pageSize: NEWS_PAGE_SIZE, signal })

    expect(client.get).toHaveBeenCalledExactlyOnceWith('/companies/3/news/', {
      params: { category: '채용', page: 2, pageSize: 5 },
      signal,
    })
  })

  it('전체(빈 분류)는 쿼리에서 뺀다', () => {
    fetchCompanyNews(3, { category: '' })

    expect(client.get.mock.calls[0][1].params.category).toBeUndefined()
  })
})

describe('뉴스 분류 칩', () => {
  it('맨 앞에 전체 합계를 두고 나머지는 서버 순서 그대로', () => {
    expect(
      newsCategoryChips([
        { category: '채용', count: 3 },
        { category: '실적', count: 1 },
      ]),
    ).toEqual([
      { value: '', label: '전체', count: 4 },
      { value: '채용', label: '채용', count: 3 },
      { value: '실적', label: '실적', count: 1 },
    ])
  })

  it('기타는 개수와 상관없이 맨 뒤', () => {
    const labels = newsCategoryChips([
      { category: '기타', count: 5 },
      { category: '채용', count: 2 },
    ]).map((chip) => chip.label)

    expect(labels).toEqual(['전체', '채용', '기타'])
  })

  it('기사가 없으면 전체 0만 남는다', () => {
    expect(newsCategoryChips([])).toEqual([{ value: '', label: '전체', count: 0 }])
  })
})

describe('뉴스 출처 줄', () => {
  const now = new Date('2026-12-20T12:00:00Z')

  it('언론사와 지난 시간을 잇는다', () => {
    expect(newsMeta({ publisher: '예시일보', publishedAt: '2026-12-20T09:00:00Z' }, now)).toBe(
      '예시일보 · 3시간 전',
    )
  })

  it('언론사가 없으면 시간만', () => {
    expect(newsMeta({ publisher: '', publishedAt: '2026-12-20T11:30:00Z' }, now)).toBe('30분 전')
  })
})

describe('더 보기', () => {
  it('뒤에 붙이고 겹친 기사는 한 번만 둔다', () => {
    const items = [{ id: 1 }, { id: 2 }]

    expect(appendNews(items, [{ id: 2 }, { id: 3 }])).toEqual([{ id: 1 }, { id: 2 }, { id: 3 }])
  })
})
