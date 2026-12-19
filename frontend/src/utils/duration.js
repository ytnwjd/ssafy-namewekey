/** 남은 시간. 예: 9분 5초, 5초 (소수는 올린다) */
export function formatRemaining(seconds) {
  const total = Math.max(0, Math.ceil(seconds))
  const minutes = Math.floor(total / 60)
  const rest = total % 60

  if (minutes === 0) {
    return `${rest}초`
  }

  return rest === 0 ? `${minutes}분` : `${minutes}분 ${rest}초`
}
