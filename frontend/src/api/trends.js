import client from '@/api/client'

export const fetchSkillComparison = (signal) =>
  client.get('/trends/skills/comparison/', { signal, timeout: 15_000 })

export async function fetchBlueskyRising(signal) {
  const status = await client.get('/trends/bluesky/status/', { signal, timeout: 15_000 })
  const last = Date.parse(status.latestBucket)
  const end = Date.parse(status.asOf)
  if (!Number.isFinite(last) || !Number.isFinite(end) || last < end - 3_600_000) {
    return { ...status, results: [] }
  }
  const rising = await client.get('/trends/bluesky/rising/', { signal, timeout: 15_000 })
  return { ...status, ...rising }
}

export async function fetchBlueskyMentions(period, signal) {
  const status = await client.get('/trends/bluesky/status/', { signal, timeout: 15_000 })

  if (status.status === 'unavailable' || status.status === 'empty') {
    return { ...status, period, results: [] }
  }

  const mentions = await client.get('/trends/bluesky/mentions/', {
    signal,
    timeout: 15_000,
    params: { period },
  })

  return { ...status, ...mentions }
}

export const fetchRoleSkillDemand = (signal) =>
  client.get('/trends/jobs/role-skills/', {
    signal,
    timeout: 15_000,
  })

export const fetchWeeklySkillDemand = (signal) =>
  client.get('/trends/jobs/weekly-skills/', {
    signal,
    timeout: 15_000,
  })
