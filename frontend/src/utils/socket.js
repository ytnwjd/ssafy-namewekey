/** WebSocket 주소. 개발은 Vite가, 운영은 nginx가 /ws를 백엔드로 넘긴다. */
export function socketUrl(path, { token, location = window.location } = {}) {
  const protocol = location.protocol === 'https:' ? 'wss:' : 'ws:'
  const query = token ? `?token=${encodeURIComponent(token)}` : ''

  return `${protocol}//${location.host}${path}${query}`
}

/**
 * 다시 연결하기 전 기다릴 시간. 1초부터 두 배씩, 최대 10초.
 * 서버가 재시작되면 모든 사용자가 같은 순간에 다시 연결하지 않게 절반~전부 사이에서 흩뜨린다.
 */
export function reconnectDelay(attempt, random = Math.random) {
  const base = Math.min(1000 * 2 ** attempt, 10_000)
  return Math.round(base * (0.5 + random() * 0.5))
}
