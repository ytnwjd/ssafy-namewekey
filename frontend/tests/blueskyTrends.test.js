import { describe, expect, it } from 'vitest'
import {
  buildMentionSeries,
  rankMentionSkills,
  selectMentionSkills,
} from '../src/utils/blueskyTrends'

describe('Bluesky mention series', () => {
  const data = {
    period: '1h',
    asOf: '2026-12-21T03:55:00Z',
    results: [
      { time: '2026-12-21T02:55:00Z', skillId: '101', mentionCount: 5 },
      { time: '2026-12-21T02:56:00Z', skillId: '102', mentionCount: 9 },
      { time: '2026-12-21T02:57:00Z', skillId: '101', mentionCount: 0 },
      { time: '2026-12-21T03:55:00Z', skillId: '101', mentionCount: 10 },
    ],
  }

  it('retains true zero, excludes other skills and end, distinguishes missing records', () => {
    const points = buildMentionSeries(data, '101', '1h')
    expect(points).toHaveLength(60)
    expect(points.slice(0, 3).map((row) => row.count)).toEqual([5, null, 0])
    expect(points.at(-1).count).toBeNull()
  })

  it('includes partial first and last hourly buckets', () => {
    const points = buildMentionSeries({ ...data, period: '24h', results: [] }, '101', '24h')
    expect(points).toHaveLength(25)
    expect(new Date(points[0].time).toISOString()).toBe('2026-12-20T03:00:00.000Z')
    expect(new Date(points.at(-1).time).toISOString()).toBe('2026-12-21T03:00:00.000Z')
  })

  it('rejects stale period data or invalid timestamps', () => {
    expect(buildMentionSeries(data, '101', '7d')).toEqual([])
    expect(buildMentionSeries({ ...data, asOf: '' }, '101', '1h')).toEqual([])
  })
})

describe('Bluesky period Top 5', () => {
  const data = {
    period: '1h',
    asOf: '2026-12-21T03:55:00Z',
    results: Array.from({ length: 6 }, (_, i) => ({
      time: '2026-12-21T03:00:00Z',
      skillId: String(i),
      name: `Skill ${i}`,
      mentionCount: i,
    })),
  }

  it('ranks all observed skills and selects only the five largest totals', () => {
    const skills = rankMentionSkills(data, '1h')
    expect(selectMentionSkills(skills)).toEqual(['5', '4', '3', '2', '1'])
    expect(skills.at(-1).total).toBe(0)
    expect(rankMentionSkills(data, '24h')).toEqual([])
  })

  it('uses multiple buckets and excludes invalid or out-of-window counts', () => {
    const skills = rankMentionSkills(
      {
        ...data,
        results: [
          ...data.results,
          { ...data.results[1], time: '2026-12-21T03:01:00Z', mentionCount: 10 },
          { ...data.results[0], time: data.asOf, mentionCount: 500 },
          { ...data.results[0], time: '2026-12-21T03:03:00Z', mentionCount: -1 },
          { ...data.results[0], time: '2026-12-21T02:54:00Z', mentionCount: 500 },
        ],
      },
      '1h',
    )
    expect(skills[0]).toMatchObject({ id: '1', total: 11 })
    expect(skills.at(-1)).toMatchObject({ id: '0', total: 0 })
  })

  it('allows fewer than five real skills and retains explicit empty selection', () => {
    const skills = rankMentionSkills({ ...data, results: data.results.slice(0, 2) }, '1h')
    expect(selectMentionSkills(skills)).toEqual(['1', '0'])
    expect(selectMentionSkills(skills, ['unknown', '0', '0'])).toEqual(['0'])
    expect(selectMentionSkills(skills, [])).toEqual([])
    expect(selectMentionSkills([])).toEqual([])
  })

  it('limits manual selection to available IDs and at most five skills', () => {
    const skills = rankMentionSkills(data, '1h')
    expect(selectMentionSkills(skills, ['0', 'missing', '1', '2', '3', '4', '5'])).toEqual([
      '0',
      '1',
      '2',
      '3',
      '4',
    ])
  })
})
