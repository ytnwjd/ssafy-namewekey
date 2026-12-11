import { describe, expect, it } from 'vitest'

import { memberSkills, parseMemberQuery, toMemberQuery } from '@/utils/wiki'

describe('구성원 카드 기술', () => {
  it('앞의 3개만 보여 주고 나머지는 개수로', () => {
    const skills = ['a', 'b', 'c', 'd', 'e'].map((slug) => ({ slug }))

    expect(memberSkills(skills)).toEqual({ shown: skills.slice(0, 3), rest: 2 })
  })

  it('3개 이하면 남는 게 없다', () => {
    expect(memberSkills([{ slug: 'a' }])).toEqual({ shown: [{ slug: 'a' }], rest: 0 })
    expect(memberSkills()).toEqual({ shown: [], rest: 0 })
  })
})

describe('구성원 목록 주소', () => {
  it('검색어는 앞뒤 공백을 빼고 page는 양의 정수만', () => {
    expect(parseMemberQuery({ q: ' 나연 ', page: '3' })).toEqual({ q: '나연', page: 3 })
  })

  it.each([[{}], [{ page: '0' }], [{ page: 'abc' }], [{ q: ['a', 'b'], page: '-1' }]])(
    '잘못된 값은 기본값 (%o)',
    (query) => {
      expect(parseMemberQuery(query)).toEqual({ q: '', page: 1 })
    },
  )

  it('기본값은 주소에서 뺀다', () => {
    expect(toMemberQuery({ q: '  ', page: 1 })).toEqual({})
    expect(toMemberQuery({ q: ' 나연', page: 2 })).toEqual({ q: '나연', page: '2' })
  })
})
