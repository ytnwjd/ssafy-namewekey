import { beforeEach, describe, expect, it, vi } from 'vitest'
import client from '@/api/client'
import { fetchSearch } from '@/api/search'
import {
  cleanSnippet,
  normalizeKeyword,
  parseSearchQuery,
  Q_MAX,
  resultLink,
  safeHighlight,
  searchBoxText,
  searchErrorMessage,
  searchLocation,
  toSearchQuery,
} from '@/utils/search'

vi.mock('@/api/client', () => ({
  default: { get: vi.fn() },
}))

describe('통합 검색 API', () => {
  beforeEach(() => {
    vi.resetAllMocks()
  })

  it('전체 탭은 검색어만 보낸다', () => {
    const signal = new AbortController().signal

    fetchSearch({ q: '카프카', type: 'all', page: 3, pageSize: 10, signal })

    expect(client.get).toHaveBeenCalledExactlyOnceWith('/search/', {
      params: { q: '카프카', type: undefined, page: undefined, pageSize: undefined },
      signal,
    })
  })

  it('종류 탭은 종류와 페이지를 보낸다', () => {
    fetchSearch({ q: '카프카', type: 'posts', page: 2, pageSize: 10 })

    expect(client.get).toHaveBeenCalledExactlyOnceWith('/search/', {
      params: { q: '카프카', type: 'posts', page: 2, pageSize: 10 },
      signal: undefined,
    })
  })
})

describe('검색어 정리', () => {
  it('공백을 하나로 줄이고 앞뒤를 자른다', () => {
    expect(normalizeKeyword('  카프카   스트림 \n')).toBe('카프카 스트림')
  })

  it('길이 제한까지 자른다', () => {
    expect(normalizeKeyword('가'.repeat(Q_MAX + 5))).toHaveLength(Q_MAX)
  })
})

describe('주소 ↔ 검색 조건', () => {
  it('주소를 읽는다', () => {
    expect(parseSearchQuery({ q: ' 토스 ', type: 'wiki', page: '2' })).toEqual({
      q: '토스',
      type: 'wiki',
      page: 2,
    })
  })

  it('잘못된 탭 · 페이지는 기본값으로', () => {
    expect(parseSearchQuery({ q: '토스', type: 'chat', page: '-1' })).toEqual({
      q: '토스',
      type: 'all',
      page: 1,
    })
    expect(parseSearchQuery({ type: 'posts', page: 'abc' })).toEqual({
      q: '',
      type: 'posts',
      page: 1,
    })
  })

  it('전체 탭에는 페이지가 없다', () => {
    expect(parseSearchQuery({ q: '토스', page: '3' }).page).toBe(1)
  })

  it('같은 키가 여러 번 오면 첫 값만 쓴다', () => {
    expect(parseSearchQuery({ q: ['토스', '카카오'] }).q).toBe('토스')
  })

  it('기본값(전체 탭 · 1페이지)은 주소에서 뺀다', () => {
    expect(toSearchQuery({ q: '토스' })).toEqual({ q: '토스' })
    expect(toSearchQuery({ q: '토스', type: 'all', page: 3 })).toEqual({ q: '토스' })
    expect(toSearchQuery({ q: '토스', type: 'jobs', page: 1 })).toEqual({ q: '토스', type: 'jobs' })
    expect(toSearchQuery({ q: '토스', type: 'jobs', page: 2 })).toEqual({
      q: '토스',
      type: 'jobs',
      page: '2',
    })
  })

  it('주소로 갔다가 다시 읽어도 같은 조건', () => {
    const filters = { q: '카프카 스트림', type: 'posts', page: 4 }

    expect(parseSearchQuery(toSearchQuery(filters))).toEqual(filters)
  })
})

describe('하이라이트 HTML', () => {
  it('mark 태그와 이스케이프된 글자는 그대로 둔다', () => {
    const html = '<mark>카프카</mark> 정리 &lt;컨슈머&gt; &amp; 오프셋'

    expect(safeHighlight(html)).toBe(html)
  })

  it('mark 말고 다른 태그는 글자로 바꾼다', () => {
    expect(safeHighlight('<mark>a</mark><script>alert(1)</script>')).toBe(
      '<mark>a</mark>&lt;script&gt;alert(1)&lt;/script&gt;',
    )
    expect(safeHighlight('<img src=x onerror=alert(1)>')).toBe('&lt;img src=x onerror=alert(1)&gt;')
  })

  it('속성이 붙은 mark도 막는다', () => {
    expect(safeHighlight('<mark onclick="x()">a</mark>')).toBe('&lt;mark onclick="x()"&gt;a</mark>')
  })

  it('값이 없으면 빈 문자열', () => {
    expect(safeHighlight(null)).toBe('')
    expect(safeHighlight(undefined)).toBe('')
  })
})

describe('결과 링크', () => {
  it('기업 위키는 기업 상세로', () => {
    expect(resultLink('wiki', { id: 7, docType: 'company', companyId: 3 })).toEqual({
      name: 'company-detail',
      params: { id: '3' },
    })
  })

  it('개인 위키는 위키 문서로', () => {
    expect(resultLink('wiki', { id: 7, docType: 'personal', companyId: null })).toEqual({
      name: 'wiki-document',
      params: { id: '7' },
    })
  })

  it('자료 · 공고는 각 상세로', () => {
    expect(resultLink('posts', { id: 5 })).toEqual({ name: 'post-detail', params: { id: '5' } })
    expect(resultLink('jobs', { id: 9 })).toEqual({ name: 'job-detail', params: { id: '9' } })
  })
})

describe('검색 실패 문구', () => {
  it('검색 엔진이 꺼져 있으면 잠시 뒤 다시 하라고', () => {
    expect(searchErrorMessage({ code: 'SEARCH_UNAVAILABLE', message: '...' })).toBe(
      '검색을 잠시 쓸 수 없어요. 잠시 후 다시 시도해 주세요.',
    )
  })

  it('그 밖에는 서버 문구, 없으면 기본 문구', () => {
    expect(searchErrorMessage({ code: 'X', message: '서버 문구' })).toBe('서버 문구')
    expect(searchErrorMessage(null)).toBe('검색 결과를 불러오지 못했어요.')
  })
})

describe('미리보기 마크다운 기호', () => {
  it('굵게 · 코드 · 제목 기호와 앞에 남은 문장 부호를 뺀다', () => {
    expect(cleanSnippet('. **1차 <mark>면접</mark>**: `Spring` 질문 ## 후기')).toBe(
      '1차 <mark>면접</mark>: Spring 질문 후기',
    )
  })

  it('링크 · 이미지는 글자만 남긴다', () => {
    expect(
      cleanSnippet('출처: [쿠팡 채용](https://example.com/a) <mark>면접</mark> ![로고](x.png)'),
    ).toBe('출처: 쿠팡 채용 <mark>면접</mark> 로고')
  })

  it('mark · 이스케이프된 글자는 그대로', () => {
    expect(cleanSnippet('&lt;컨슈머&gt; <mark>그룹</mark>')).toBe(
      '&lt;컨슈머&gt; <mark>그룹</mark>',
    )
  })
})

describe('검색창 (SearchBox)', () => {
  it('검색어를 정리해 검색 결과 전체 탭으로 간다', () => {
    expect(searchLocation('  Spring   Boot  ')).toEqual({
      name: 'search',
      query: { q: 'Spring Boot' },
    })
    expect(searchLocation('x'.repeat(Q_MAX + 10)).query.q).toHaveLength(Q_MAX)
  })

  it('비었거나 공백뿐이면 이동하지 않는다', () => {
    expect(searchLocation('')).toBeNull()
    expect(searchLocation('   \t ')).toBeNull()
  })

  it('결과 화면에서 다시 검색하면 탭 · 페이지를 초기화한다', () => {
    // 지금 주소가 공고 탭 3페이지여도 새 검색은 전체 탭 1페이지
    expect(searchLocation('면접 후기').query).toEqual({ q: '면접 후기' })
  })

  it('검색 결과 화면이면 주소의 검색어로 채우고, 다른 화면이면 비운다', () => {
    const results = { name: 'search', query: { q: '  코테  ', type: 'job', page: '3' } }
    expect(searchBoxText(results)).toBe('코테')
    expect(searchBoxText({ name: 'search', query: { q: ['Docker', 'AWS'] } })).toBe('Docker')
    expect(searchBoxText({ name: 'search', query: {} })).toBe('')
    expect(searchBoxText({ name: 'main', query: { q: '코테' } })).toBe('')
  })
})
