export function roleSkillRate(count, total) {
  if (!Number.isFinite(count) || !Number.isFinite(total) || count < 0 || total <= 0) {
    return null
  }

  return (count / total) * 100
}

export function formatRoleSkillRate(count, total) {
  const rate = roleSkillRate(count, total)
  return rate === null ? '—' : `${rate.toFixed(1)}%`
}
