/** MR !103 returns sparse UTC buckets grouped by skill. Missing buckets are unknown, not zero. */
export const PERIODS = [
  { value: '1h', label: '1시간', hours: 1, step: 60_000 },
  { value: '24h', label: '24시간', hours: 24, step: 3_600_000 },
  { value: '7d', label: '7일', hours: 168, step: 3_600_000 },
]

export function buildMentionSeries(data, skillId, period) {
  const config = PERIODS.find((item) => item.value === period)
  const end = Date.parse(data?.asOf)
  if (!config || data?.period !== period || !skillId || !Number.isFinite(end)) return []
  const start = end - config.hours * 3_600_000
  const first = Math.floor(start / config.step) * config.step
  const values = new Map()
  for (const row of data.results ?? []) {
    const time = Date.parse(row.time)
    if (
      String(row.skillId) === String(skillId) &&
      Number.isFinite(time) &&
      time >= first &&
      time < end &&
      Number.isInteger(row.mentionCount) &&
      row.mentionCount >= 0
    ) {
      values.set(time, row.mentionCount)
    }
  }
  const points = []
  for (let time = first; time < end; time += config.step) {
    points.push({ time, count: values.get(time) ?? null })
  }
  return points
}

/** Rank by observed counts in the requested period, not by 1h growth. */
export function rankMentionSkills(data, period) {
  if (data?.period !== period || !Array.isArray(data.results)) return []
  const grouped = new Map()
  for (const row of data.results) {
    if (row.skillId == null || typeof row.name !== 'string' || !row.name.trim()) continue
    const id = String(row.skillId)
    if (!grouped.has(id)) grouped.set(id, { id, name: row.name, results: [] })
    grouped.get(id).results.push(row)
  }
  return [...grouped.values()]
    .map(({ id, name, results }) => {
      const points = buildMentionSeries({ ...data, results }, id, period)
      return {
        id,
        name,
        total: points.reduce((sum, point) => sum + (point.count ?? 0), 0),
        observed: points.some((point) => point.count !== null),
      }
    })
    .filter((row) => row.observed)
    .sort((a, b) => b.total - a.total || a.id.localeCompare(b.id))
}

/** Null means automatic Top 5. An empty array is an explicit empty selection. */
export function selectMentionSkills(skills, manualIds = null) {
  const available = new Set(skills.map((skill) => skill.id))
  if (manualIds === null) return skills.slice(0, 5).map((skill) => skill.id)
  return [...new Set(manualIds)].filter((id) => available.has(id)).slice(0, 5)
}
