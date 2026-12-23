const COLORS = ['#76834c', '#eb961e', '#a9bd70']

export function formatWeekLabel(week) {
  if (!week?.startDate) return '—'

  const [, month, day] = week.startDate.split('-')

  return `${Number(month)}/${Number(day)}${week.isPartial ? '*' : ''}`
}

export function buildWeeklySkillChart(data) {
  const weeks = data?.weeks ?? []
  const series = data?.series ?? []

  return {
    labels: weeks.map(formatWeekLabel),
    datasets: series.map((skill, index) => {
      const points = new Map((skill.points ?? []).map((point) => [point.weekStart, point]))

      const color = COLORS[index % COLORS.length]

      return {
        label: skill.name,
        data: weeks.map((week) => {
          const rate = points.get(week.startDate)?.rate
          return Number.isFinite(rate) ? rate : null
        }),
        borderColor: color,
        backgroundColor: color,
        borderWidth: 2,
        pointRadius: 2,
        pointHoverRadius: 5,
        fill: false,
        spanGaps: false,
      }
    }),
  }
}
