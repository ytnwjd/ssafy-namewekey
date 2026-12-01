const CHANNEL_NAME = 'wekey-auth'

let channel = null

function getChannel() {
  // 지원하지 않는 브라우저에서는 탭 동기화만 빠지고 나머지는 그대로 동작한다.
  if (!channel && globalThis.BroadcastChannel) {
    channel = new BroadcastChannel(CHANNEL_NAME)
  }

  return channel
}

/** 다른 탭에 로그인을 알린다. 토큰은 보내지 않는다. */
export function announceLogin(userId) {
  getChannel()?.postMessage({ type: 'login', userId })
}

/** 다른 탭에 로그아웃을 알린다. */
export function announceLogout() {
  getChannel()?.postMessage({ type: 'logout' })
}

/** 다른 탭의 로그인 · 로그아웃을 받는다. */
export function listenAuth({ onLogin, onLogout }) {
  getChannel()?.addEventListener('message', ({ data }) => {
    if (data?.type === 'login') {
      onLogin(data.userId)
    } else if (data?.type === 'logout') {
      onLogout()
    }
  })
}
