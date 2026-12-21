import { expect, it } from 'vitest'

import { jobTab } from '@/utils/jobs'
import { upcomingDeadlines } from '@/utils/main'

it('지원하는 탭만 복원한다', () => {
  expect(jobTab('recommended')).toBe('recommended')
  expect(jobTab('scraps')).toBe('scraps')
  expect(jobTab(['scraps'])).toBe('all')
  expect(jobTab('invalid')).toBe('all')
  expect(jobTab()).toBe('all')
})

it('같은 날 마감 시각이 지난 공고는 제외한다', () => {
  const now = new Date(2026, 11, 24, 12)
  const jobs = [11, 12, 13].map((id) => ({ id, deadlineAt: new Date(2026, 11, 24, id) }))
  expect(upcomingDeadlines(jobs, { now }).map((item) => item.id)).toEqual([12, 13])
})
