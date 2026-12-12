import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { formatDate } from '@/utils/date'
import {
  CAREER_OPTIONS,
  JOB_ROLE_OPTIONS,
  ORDERING_OPTIONS,
  DEFAULT_JOB_FILTERS,
  CLOSED_OPTIONS,
  SCRAP_ORDERING_OPTIONS,
  careerLabel,
  jobRoleLabel,
  deadlineLabel,
  hasMatchScore,
} from '@/utils/jobs'

describe('채용 공고 필터 계약', () => {
  it('기본 필터는 백엔드 API 계약과 일치한다', () => {
    expect(DEFAULT_JOB_FILTERS).toEqual({
      q: '',
      location: '',
      careerType: '',
      jobRole: '',
      skills: '',
      isClosed: false,
      ordering: 'latest',
    })
  })

  it('기본 필터 객체는 변경할 수 없다', () => {
    expect(Object.isFrozen(DEFAULT_JOB_FILTERS)).toBe(true)
  })

  it('공고 정렬 옵션은 백엔드 허용 값만 제공한다', () => {
    expect(ORDERING_OPTIONS.map((option) => option.value)).toEqual(['latest', 'deadline', 'match'])
  })

  it('마감 필터는 Boolean 값만 제공한다', () => {
    expect(CLOSED_OPTIONS.map((option) => option.value)).toEqual([false, true])
  })

  it('스크랩 정렬 옵션은 백엔드 허용 값과 일치한다', () => {
    expect(SCRAP_ORDERING_OPTIONS.map((option) => option.value)).toEqual([
      '-created_at',
      'deadline_at',
    ])
  })

  it('경력 및 직군 옵션은 중복되지 않는다', () => {
    for (const options of [CAREER_OPTIONS, JOB_ROLE_OPTIONS]) {
      const values = options.map((option) => option.value)
      expect(new Set(values).size).toBe(values.length)
    }
  })
})

describe('경력 및 직군 표시', () => {
  it.each([
    ['new', '신입'],
    ['experienced', '경력'],
    ['any', '경력 무관'],
    [null, '미기재'],
  ])('경력 %s를 %s로 표시한다', (value, expected) => {
    expect(careerLabel(value)).toBe(expected)
  })

  it('등록된 직군은 한글 이름으로 표시한다', () => {
    expect(jobRoleLabel('backend')).toBe('백엔드')
  })

  it('등록되지 않은 직군은 원본 값을 유지한다', () => {
    expect(jobRoleLabel('unknown-role')).toBe('unknown-role')
  })
})

describe('채용 마감 상태 표시', () => {
  const NOW = '2026-12-12T03:00:00.000Z'
  const PAST = '2026-12-12T02:59:59.999Z'
  const FUTURE = '2026-12-12T03:00:00.001Z'

  beforeEach(() => {
    vi.useFakeTimers()
    vi.setSystemTime(new Date(NOW))
  })

  afterEach(() => {
    vi.useRealTimers()
  })

  it.each([
    {
      isClosed: true,
      isAlwaysOpen: true,
      deadlineAt: null,
    },
    {
      isClosed: true,
      isAlwaysOpen: false,
      deadlineAt: null,
    },
    {
      isClosed: true,
      isAlwaysOpen: false,
      deadlineAt: FUTURE,
    },
    {
      isClosed: true,
      isAlwaysOpen: false,
      deadlineAt: PAST,
    },
  ])('서버 마감 상태를 우선한다: %j', (job) => {
    expect(deadlineLabel(job)).toBe('채용 마감')
  })

  it('모집 중인 상시 채용 공고를 표시한다', () => {
    expect(
      deadlineLabel({
        isClosed: false,
        isAlwaysOpen: true,
        deadlineAt: null,
      }),
    ).toBe('상시 채용')
  })

  it('모집 중이지만 마감일이 없는 공고를 표시한다', () => {
    expect(
      deadlineLabel({
        isClosed: false,
        isAlwaysOpen: false,
        deadlineAt: null,
      }),
    ).toBe('마감일 미정')
  })

  it('서버가 모집 중으로 판단하면 과거 마감일이어도 상태를 유지한다', () => {
    expect(
      deadlineLabel({
        isClosed: false,
        isAlwaysOpen: false,
        deadlineAt: PAST,
      }),
    ).toBe(`마감 ${formatDate(PAST)}`)
  })

  it('모집 중인 미래 마감일을 표시한다', () => {
    expect(
      deadlineLabel({
        isClosed: false,
        isAlwaysOpen: false,
        deadlineAt: FUTURE,
      }),
    ).toBe(`마감 ${formatDate(FUTURE)}`)
  })

  it('서버 상태가 없으면 과거 마감일을 마감 처리한다', () => {
    expect(deadlineLabel({ deadlineAt: PAST })).toBe('채용 마감')
  })

  it('서버 상태가 없으면 미래 마감일을 표시한다', () => {
    expect(deadlineLabel({ deadlineAt: FUTURE })).toBe(`마감 ${formatDate(FUTURE)}`)
  })

  it('마감 시각과 현재 시각이 같으면 아직 마감되지 않는다', () => {
    expect(deadlineLabel({ deadlineAt: NOW })).toBe(`마감 ${formatDate(NOW)}`)
  })

  it('서버 상태가 없는 상시 채용 공고를 표시한다', () => {
    expect(
      deadlineLabel({
        isAlwaysOpen: true,
        deadlineAt: PAST,
      }),
    ).toBe('상시 채용')
  })

  it('서버 상태와 마감일이 모두 없으면 마감일 미정이다', () => {
    expect(deadlineLabel({})).toBe('마감일 미정')
  })

  it('서버 상태가 null이면 마감일 기반으로 판단한다', () => {
    expect(
      deadlineLabel({
        isClosed: null,
        deadlineAt: PAST,
      }),
    ).toBe('채용 마감')
  })
})

describe('매칭 점수 유효성', () => {
  it.each([0, 1, 50, 100])('숫자 점수 %s를 유효한 점수로 판단한다', (score) => {
    expect(hasMatchScore({ matchScore: score })).toBe(true)
  })

  it.each([null, undefined, NaN, Infinity, -Infinity, '50'])(
    '비유효 점수 %s를 제외한다',
    (score) => {
      expect(hasMatchScore({ matchScore: score })).toBe(false)
    },
  )
})
