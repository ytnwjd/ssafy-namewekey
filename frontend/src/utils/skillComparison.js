const formatter = new Intl.NumberFormat('ko-KR')
export const formatCount = (value) => (value == null ? '—' : formatter.format(value))
export const rate = (count, total) =>
  Number.isFinite(count) && Number.isFinite(total) && total > 0 ? (100 * count) / total : null
export const formatRate = (value) => (value == null ? '—' : `${value.toFixed(1)}%`)
export const formatStamp = (value) => {
  if (!value || !Number.isFinite(Date.parse(value))) return '—'
  return new Intl.DateTimeFormat('ko-KR', {
    timeZone: 'Asia/Seoul',
    month: 'numeric',
    day: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
    hourCycle: 'h23',
  }).format(new Date(value))
}

export function comparisonRows(data, { search = '', order = 'market' } = {}) {
  if (!data) return []
  const term = search.trim().toLowerCase()
  return (data.results ?? [])
    .filter((row) =>
      term
        ? [row.name, row.slug].some((value) => value.toLowerCase().includes(term))
        : [row.marketCount, row.classCount, row.blueskyCount, row.githubCount].some(
            (value) => value > 0,
          ),
    )
    .map((row) => {
      const market = rate(row.marketCount, data.market.total)
      const classroom = rate(row.classCount, data.classroom.total)
      return {
        ...row,
        market,
        classroom,
        bluesky: rate(row.blueskyCount, data.bluesky.total),
        github: rate(row.githubCount, data.github.total),
        gap: market == null || classroom == null ? null : market - classroom,
      }
    })
    .sort(
      (a, b) =>
        (b[order] ?? -Infinity) - (a[order] ?? -Infinity) ||
        (b.market ?? -Infinity) - (a.market ?? -Infinity) ||
        (b.bluesky ?? -Infinity) - (a.bluesky ?? -Infinity) ||
        (b.classroom ?? -Infinity) - (a.classroom ?? -Infinity) ||
        a.slug.localeCompare(b.slug),
    )
}

export function risingEmptyText(data) {
  if (data?.status === 'unavailable') return 'Bluesky 집계 저장소가 아직 연결되지 않았어요.'
  if (!data?.latestBucket) return '아직 수신된 기술 언급 집계가 없어요.'
  if (data.status === 'stale')
    return '최근 집계가 지연되고 있어요. 마지막 수신 시각을 확인해 주세요.'
  return '최근 1시간 동안 언급량이 증가한 기술이 없어요.'
}
