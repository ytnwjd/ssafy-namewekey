import { onBeforeUnmount, ref, watch } from 'vue'

import { refreshAccessToken, toCamel } from '@/api/client'
import { useAuthStore } from '@/stores/auth'
import { CLOSE_FORBIDDEN, CLOSE_UNAUTHORIZED } from '@/utils/chat'
import { reconnectDelay, socketUrl } from '@/utils/socket'

/** 연결을 시작한 뒤 chat.ready를 이만큼 못 받으면 끊고 다시 연결한다. */
export const READY_TIMEOUT = 10_000

/**
 * 채팅방 하나에 WebSocket으로 연결한다. 방이 바뀌면 다시 연결한다.
 *
 * - 서버는 거절할 때도 먼저 accept하고 닫아서 onopen만으로는 성공을 알 수 없다.
 *   서버가 권한 확인을 마치고 보내는 chat.ready를 받아야 연결된 것(open)으로 본다.
 * - 토큰이 만료돼 닫히면(4401) 토큰을 새로 받아 바로 다시 연결한다.
 *   새 토큰으로도 4401이면 반복하지 않고 멈춘다(unauthorized).
 * - 권한이 없어 닫히면(4403) 다시 연결하지 않는다.
 * - 연결을 시작하고 READY_TIMEOUT 안에 chat.ready가 오지 않으면 끊고 다시 연결한다.
 *   chat.ready를 보내지 않는 옛 서버(배포 중 잠깐)에 붙어도 connecting에 멈추지 않고,
 *   새 서버가 뜨면 다음 재연결에서 붙는다.
 * - 그 밖에 끊기면 1초부터 최대 10초 간격(조금씩 흩뜨림)으로 다시 연결한다.
 *   간격과 토큰 재발급 여부는 chat.ready를 받았을 때만 처음으로 되돌린다.
 *
 * status: idle | connecting | open | reconnecting | forbidden | unauthorized
 */
export function useChatSocket(roomId, { onMessage, onReaction, onError, onOpen } = {}) {
  const auth = useAuthStore()
  const status = ref('idle')

  let socket = null
  let attempt = 0
  let timer = null
  let readyTimer = null
  let refreshedOnce = false

  function cleanup() {
    clearTimeout(timer)
    clearTimeout(readyTimer)
    timer = null
    readyTimer = null

    if (socket) {
      // 우리가 닫는 연결은 다시 연결하지 않도록 핸들러를 먼저 뗀다
      socket.onmessage = socket.onclose = null
      socket.close()
      socket = null
    }
  }

  function scheduleReconnect(id) {
    status.value = 'reconnecting'
    timer = setTimeout(() => open(id), reconnectDelay(attempt))
    attempt += 1
  }

  async function handleClose(id, event) {
    clearTimeout(readyTimer)
    readyTimer = null
    socket = null

    if (event.code === CLOSE_FORBIDDEN) {
      status.value = 'forbidden'
      return
    }

    if (event.code === CLOSE_UNAUTHORIZED) {
      // 토큰을 새로 받아 연결했는데도 거절되면 토큰 문제가 아니다. 반복하지 않는다
      if (refreshedOnce) {
        status.value = 'unauthorized'
        return
      }

      refreshedOnce = true

      try {
        await refreshAccessToken()
      } catch {
        // 로그인이 끝났으면 client가 로그인 화면으로 보낸다
        status.value = 'idle'
        return
      }

      if (roomId.value === id) {
        open(id)
      }
      return
    }

    scheduleReconnect(id)
  }

  function open(id) {
    cleanup()

    if (!id || !auth.accessToken) {
      status.value = 'idle'
      return
    }

    status.value = attempt === 0 ? 'connecting' : 'reconnecting'
    socket = new WebSocket(socketUrl(`/ws/chat/${id}/`, { token: auth.accessToken }))

    // chat.ready가 오지 않으면 (옛 서버 · 응답 없는 서버) 우리가 끊고 다시 연결한다
    readyTimer = setTimeout(() => {
      readyTimer = null
      cleanup()
      scheduleReconnect(id)
    }, READY_TIMEOUT)

    socket.onmessage = (event) => {
      let data

      try {
        data = toCamel(JSON.parse(event.data))
      } catch {
        return
      }

      if (data.type === 'chat.ready') {
        clearTimeout(readyTimer)
        readyTimer = null
        status.value = 'open'
        attempt = 0
        refreshedOnce = false
        onOpen?.()
      } else if (data.type === 'chat.message') {
        onMessage?.(data.message, data.clientId)
      } else if (data.type === 'chat.reaction') {
        onReaction?.(data)
      } else if (data.type === 'chat.error') {
        onError?.(data)
      }
    }

    socket.onclose = (event) => handleClose(id, event)
  }

  /** 메시지를 보낸다. 연결이 안 돼 있으면 false. */
  function send(content, clientId) {
    if (status.value !== 'open' || !socket) {
      return false
    }

    socket.send(JSON.stringify({ type: 'chat.send', content, client_id: clientId }))
    return true
  }

  watch(
    roomId,
    (id) => {
      attempt = 0
      refreshedOnce = false
      open(id)
    },
    { immediate: true },
  )

  onBeforeUnmount(cleanup)

  return { status, send }
}
