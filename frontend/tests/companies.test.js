import { describe, expect, it } from 'vitest'

import {
  companyAliases,
  companyInitial,
  parseCompanyQuery,
  toCompanyQuery,
} from '@/utils/companies'

describe('기업 목록 주소', () => {
  it('검색어는 앞뒤 공백을 빼고, 정렬 · page는 허용된 값만', () => {
    expect(parseCompanyQuery({ q: ' 네이버 ', ordering: '-last_edited_at', page: '2' })).toEqual({
      q: '네이버',
      ordering: '-last_edited_at',
      page: 2,
    })
  })

  it.each([
    [{}],
    [{ ordering: 'id', page: '0' }],
    [{ page: 'abc' }],
    [{ q: ['', 'b'], ordering: ['name'], page: '-1' }],
  ])('잘못된 값은 기본값 (%o)', (query) => {
    expect(parseCompanyQuery(query)).toEqual({ q: '', ordering: 'name', page: 1 })
  })

  it('기본값은 주소에서 뺀다', () => {
    expect(toCompanyQuery({ q: '  ', ordering: 'name', page: 1 })).toEqual({})
    expect(toCompanyQuery({ q: ' 토스', ordering: '-last_edited_at', page: 3 })).toEqual({
      q: '토스',
      ordering: '-last_edited_at',
      page: '3',
    })
  })
})

describe('기업 카드', () => {
  it('로고 대신 첫 글자. 영문은 대문자', () => {
    expect(companyInitial(' 네이버')).toBe('네')
    expect(companyInitial('kakao')).toBe('K')
    expect(companyInitial('')).toBe('?')
  })

  it('별칭은 2개까지, 나머지는 개수로', () => {
    expect(companyAliases(['a', 'b', 'c'])).toEqual({ shown: ['a', 'b'], rest: 1 })
    expect(companyAliases(['a'])).toEqual({ shown: ['a'], rest: 0 })
    expect(companyAliases()).toEqual({ shown: [], rest: 0 })
  })
})
