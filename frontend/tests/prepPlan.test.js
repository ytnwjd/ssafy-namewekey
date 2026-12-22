import { describe, expect, it } from 'vitest'

import { planFailureMessage, planJobs, totalWeeks, wikiSteps } from '@/utils/prepPlan'

const steps = [
  { skill: { slug: 'docker', name: 'Docker', required: true }, tasks: 'Compose', weeks: 1 },
  { skill: { slug: 'aws', name: 'AWS', required: false }, tasks: 'EC2 배포', weeks: 2 },
]

describe('planJobs', () => {
  it('마감된 공고를 빼고 앞에서 정해진 수만 탭으로 만든다', () => {
    const scraps = [
      { id: 1, title: '백엔드', companyName: 'A사', isClosed: true },
      { id: 2, title: '서버', companyName: 'B사', isClosed: false, matchScore: 70 },
      { id: 3, title: '데이터', companyName: 'C사', isClosed: false },
      { id: 4, title: '클라우드', companyName: 'D사', isClosed: false },
    ]

    expect(planJobs(scraps, 2)).toEqual([
      { id: 2, title: '서버', companyName: 'B사' },
      { id: 3, title: '데이터', companyName: 'C사' },
    ])
  })

  it('목록이 없으면 빈 배열', () => {
    expect(planJobs(undefined)).toEqual([])
  })
})

describe('totalWeeks · wikiSteps', () => {
  it('기간을 더하고, 위키 추가에는 slug · 할 일 · 기간만 보낸다', () => {
    expect(totalWeeks(steps)).toBe(3)
    expect(totalWeeks(null)).toBe(0)
    expect(wikiSteps(steps)).toEqual([
      { skill: 'docker', tasks: 'Compose', weeks: 1 },
      { skill: 'aws', tasks: 'EC2 배포', weeks: 2 },
    ])
  })
})

describe('방어 처리', () => {
  it('기간이 숫자 문자열 · 빈 값이어도 NaN이 나오지 않는다', () => {
    const mixed = [
      { weeks: '3' },
      { weeks: undefined },
      { weeks: null },
      { weeks: 'x' },
      { weeks: 2 },
    ]

    expect(totalWeeks(mixed)).toBe(5)
  })

  it('기술이 없는 단계는 위키 추가 본문에서 뺀다', () => {
    const mixed = [steps[0], { tasks: '기술 없음', weeks: 1 }, { skill: {}, tasks: 'slug 없음' }]

    expect(wikiSteps(mixed)).toEqual([{ skill: 'docker', tasks: 'Compose', weeks: 1 }])
  })
})

describe('planFailureMessage', () => {
  it('서버 문구를 그대로 쓰고, 없으면 기본 문구', () => {
    expect(planFailureMessage({ message: '하루 10번까지' })).toBe('하루 10번까지')
    expect(planFailureMessage(null)).toContain('플랜을 만들지 못했어요')
    expect(planFailureMessage({}, '추가 실패')).toBe('추가 실패')
  })
})
