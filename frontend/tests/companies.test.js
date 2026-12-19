import { describe, expect, it } from 'vitest'

import {
  companyAliases,
  companyInitial,
  companySubmitError,
  createCompanyForm,
  homepageLabel,
  homepageLink,
  NAME_MAX,
  parseAliases,
  parseCompanyQuery,
  Q_MAX,
  toCompanyPayload,
  toCompanyQuery,
  validateCompanyForm,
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

describe('기업 추가 폼', () => {
  it('별칭은 쉼표로 나누고, 빈 값 · 이름과 같은 값 · 겹치는 값(공백 · 대소문자 무시)은 뺀다', () => {
    expect(parseAliases(' Woori ,woori, 우리 회사,, 배달의  민족 ', '우리회사')).toEqual([
      'Woori',
      '배달의 민족',
    ])
  })

  it('이름은 글자 · 숫자가 있어야 하고 길이 제한을 지킨다', () => {
    const form = { ...createCompanyForm(), name: '  !! ' }

    expect(validateCompanyForm(form)).toEqual({ name: '기업 이름을 입력해 주세요.' })
    expect(validateCompanyForm({ ...form, name: '가'.repeat(101) }).name).toContain('100자')
    expect(validateCompanyForm({ ...form, name: '42dot' })).toEqual({})
  })

  it('별칭 수 · 길이, 업종 길이', () => {
    const base = { ...createCompanyForm(), name: '회사' }
    const many = Array.from({ length: 11 }, (_, index) => `별칭${index}`).join(',')

    expect(validateCompanyForm({ ...base, aliases: many }).aliases).toContain('10개')
    expect(validateCompanyForm({ ...base, aliases: '가'.repeat(51) }).aliases).toContain('50자')
    expect(validateCompanyForm({ ...base, industry: '가'.repeat(31) }).industry).toContain('30자')
  })

  it('보낼 본문은 공백을 정리한다', () => {
    expect(
      toCompanyPayload({ name: ' 우리  회사 ', aliases: 'Woori, ', industry: ' IT ' }),
    ).toEqual({
      name: '우리 회사',
      aliases: ['Woori'],
      industry: 'IT',
    })
  })
})

describe('기업 추가 실패', () => {
  it('겹치면 후보를 돌려준다', () => {
    const candidates = [{ id: 1, name: '네이버', aliases: [] }]

    expect(
      companySubmitError({
        code: 'COMPANY_DUPLICATED',
        message: '이미 있는 기업이에요.',
        details: { candidates },
      }),
    ).toEqual({ fields: {}, message: '이미 있는 기업이에요.', candidates })
  })

  it('필드 검사 실패는 필드 문구로. 별칭은 목록 안쪽 문구까지 찾는다', () => {
    const error = {
      code: 'VALIDATION_ERROR',
      message: '입력값을 확인해 주세요.',
      details: { name: ['이름 문구'], aliases: { 2: ['별칭 문구'] } },
    }

    expect(companySubmitError(error)).toEqual({
      fields: { name: '이름 문구', aliases: '별칭 문구' },
      message: '',
      candidates: [],
    })
  })

  it('그 밖의 실패는 전체 문구', () => {
    expect(
      companySubmitError({ code: 'BANNED_WORD_INCLUDED', message: '쓸 수 없는 단어가 있어요' }),
    ).toEqual({
      fields: {},
      message: '쓸 수 없는 단어가 있어요',
      candidates: [],
    })
  })
})

describe('비슷한 기업 검색 길이', () => {
  it('기업 이름을 그대로 검색어로 보낼 수 있다 (검색 제한 >= 이름 제한)', () => {
    expect(Q_MAX).toBeGreaterThanOrEqual(NAME_MAX)
  })
})

describe('홈페이지 주소', () => {
  it('http(s) 주소만 링크로 쓴다', () => {
    expect(homepageLink(' https://www.example.com/ ')).toBe('https://www.example.com/')
    expect(homepageLink('http://example.com')).toBe('http://example.com')
    expect(homepageLink('javascript:alert(1)')).toBe('')
    expect(homepageLink('example.com')).toBe('')
    expect(homepageLink()).toBe('')
  })

  it('보여 줄 때는 https:// · www. · 끝 /를 뺀다', () => {
    expect(homepageLabel('https://www.example.com/')).toBe('example.com')
    expect(homepageLabel('http://careers.example.com/ko')).toBe('careers.example.com/ko')
  })
})
