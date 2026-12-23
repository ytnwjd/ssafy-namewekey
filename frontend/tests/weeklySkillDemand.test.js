import { describe, expect, it, vi } from 'vitest'
import client from '@/api/client'
import { fetchWeeklySkillDemand } from '@/api/trends'
import { buildWeeklySkillChart, formatWeekLabel } from '@/utils/weeklySkillDemand'

vi.mock('@/api/client', () => ({
  default: {
    get: vi.fn(),
  },
}))

describe('fetchWeeklySkillDemand', () => {
  it('requests the weekly skill demand endpoint', async () => {
    const signal = new AbortController().signal
    const response = { weeks: [], series: [] }

    client.get.mockResolvedValueOnce(response)

    expect(await fetchWeeklySkillDemand(signal)).toEqual(response)

    expect(client.get).toHaveBeenCalledWith('/trends/jobs/weekly-skills/', {
      signal,
      timeout: 15_000,
    })
  })
})

describe('formatWeekLabel', () => {
  it('marks the current partial week', () => {
    expect(
      formatWeekLabel({
        startDate: '2026-12-21',
        isPartial: true,
      }),
    ).toBe('12/21*')
  })

  it('formats a completed week', () => {
    expect(
      formatWeekLabel({
        startDate: '2026-12-07',
        isPartial: false,
      }),
    ).toBe('12/7')
  })
})

describe('buildWeeklySkillChart', () => {
  it('preserves empty intervals without converting them to zero', () => {
    const chart = buildWeeklySkillChart({
      weeks: [
        { startDate: '2026-12-07' },
        { startDate: '2026-12-14' },
        { startDate: '2026-12-21', isPartial: true },
      ],
      series: [
        {
          slug: 'python',
          name: 'Python',
          points: [
            { weekStart: '2026-12-21', rate: 0 },
            { weekStart: '2026-12-07', rate: 45.5 },
            { weekStart: '2026-12-14', rate: null },
          ],
        },
      ],
    })

    expect(chart.labels).toEqual(['12/7', '12/14', '12/21*'])

    expect(chart.datasets[0].data).toEqual([45.5, null, 0])

    expect(chart.datasets[0].spanGaps).toBe(false)
  })

  it('handles an empty response', () => {
    expect(buildWeeklySkillChart(undefined)).toEqual({
      labels: [],
      datasets: [],
    })
  })
})
