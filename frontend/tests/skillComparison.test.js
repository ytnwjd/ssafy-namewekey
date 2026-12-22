import { describe, expect, it } from 'vitest'
import { comparisonRows, formatRate, rate, risingEmptyText } from '../src/utils/skillComparison'

const data = {
  market: { total: 10 },
  classroom: { total: 5 },
  bluesky: { total: 40 },
  github: { total: 100 },
  results: [
    {
      slug: 'python',
      name: 'Python',
      marketCount: 8,
      classCount: 2,
      blueskyCount: 10,
      githubCount: 50,
    },
    {
      slug: 'kafka',
      name: 'Kafka',
      marketCount: 3,
      classCount: 0,
      blueskyCount: 30,
      githubCount: null,
    },
    {
      slug: 'java',
      name: 'Java',
      marketCount: 0,
      classCount: 0,
      blueskyCount: null,
      githubCount: null,
    },
  ],
}

describe('source-specific skill metrics', () => {
  it('does not combine developer metrics and preserves null vs zero', () => {
    const [python, kafka] = comparisonRows(data)
    expect([python.market, python.classroom, python.bluesky, python.github, python.gap]).toEqual([
      80, 40, 25, 50, 40,
    ])
    expect(kafka.classroom).toBe(0)
    expect(kafka.github).toBeNull()
    expect(rate(0, 0)).toBeNull()
    expect(formatRate(null)).toBe('—')
  })

  it('sorts independently and supports searching unobserved dictionary skills', () => {
    expect(comparisonRows(data, { order: 'bluesky' })[0].slug).toBe('kafka')
    expect(comparisonRows(data, { search: 'java' })[0].slug).toBe('java')
    expect(comparisonRows(data)).toHaveLength(2)
  })

  it('keeps unknown denominator unknown and distinguishes stale collection', () => {
    const rows = comparisonRows({ ...data, classroom: { total: null } })
    expect(rows[0].gap).toBeNull()
    expect(risingEmptyText({ status: 'unavailable' })).toContain('연결되지')
    expect(risingEmptyText({ status: 'stale', latestBucket: '2026-12-21T00:00:00Z' })).toContain(
      '지연',
    )
  })
})
