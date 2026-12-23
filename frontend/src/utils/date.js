const KST = 'Asia/Seoul'

const partsFormat = new Intl.DateTimeFormat('en-US', {
  timeZone: KST,
  hourCycle: 'h23',
  year: 'numeric',
  month: '2-digit',
  day: '2-digit',
  hour: '2-digit',
  minute: '2-digit',
})

const longDateFormat = new Intl.DateTimeFormat('ko-KR', {
  timeZone: KST,
  year: 'numeric',
  month: 'long',
  day: 'numeric',
  weekday: 'long',
})

function toDate(value) {
  if (value === null || value === undefined || value === '') {
    return null
  }

  const date = new Date(value)

  return Number.isNaN(date.getTime()) ? null : date
}

function toParts(value) {
  const date = toDate(value)

  if (!date) {
    return null
  }

  return Object.fromEntries(partsFormat.formatToParts(date).map(({ type, value }) => [type, value]))
}

/** KST 날짜. 예: 2026.12.11 (값이 없거나 잘못되면 빈 문자열) */
export function formatDate(value) {
  const parts = toParts(value)

  return parts ? `${parts.year}.${parts.month}.${parts.day}` : ''
}

/** 요일까지 쓴 KST 날짜. 예: 2026년 12월 11일 금요일 */
export function formatLongDate(value) {
  const date = toDate(value)

  return date ? longDateFormat.format(date) : ''
}

/** KST 시각. 예: 14:30 */
export function formatTime(value) {
  const parts = toParts(value)

  return parts ? `${parts.hour}:${parts.minute}` : ''
}

/** KST 날짜와 시각. 예: 2026.12.11 14:30 */
export function formatDateTime(value) {
  return toParts(value) ? `${formatDate(value)} ${formatTime(value)}` : ''
}

/** 지난 시간. 1분 미만은 '방금 전', 일주일부터는 날짜로 보여준다. */
export function formatRelative(value, now = new Date()) {
  const date = toDate(value)

  if (!date) {
    return ''
  }

  const minutes = Math.floor((new Date(now) - date) / 60_000)

  if (minutes < 1) {
    return '방금 전'
  }

  if (minutes < 60) {
    return `${minutes}분 전`
  }

  const hours = Math.floor(minutes / 60)

  if (hours < 24) {
    return `${hours}시간 전`
  }

  const days = Math.floor(hours / 24)

  return days < 7 ? `${days}일 전` : formatDate(date)
}
