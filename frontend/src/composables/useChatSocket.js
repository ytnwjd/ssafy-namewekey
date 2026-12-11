import { onBeforeUnmount, ref, watch } from 'vue'

import { refreshAccessToken, toCamel } from '@/api/client'
import { useAuthStore } from '@/stores/auth'
import { CLOSE_FORBIDDEN, CLOSE_UNAUTHORIZED } from '@/utils/chat'
import { reconnectDelay, socketUrl } from '@/utils/socket'

/**
 * 채팅방 하나에 WebSocket으로 연결한다. 방이 바뀌면 다시 연결한다.
 *
 * - 토큰이 만료돼 닫히면(4401) 토큰을 새로 받아 바로 다시 연결한다.
 * - 권한이 없어 닫히면(4403) 다시 연결하지 않는다.
 * - 그 밖에 끊기면 1초부터 최대 10초 간격으로 다시 연결한다.
 *
 * status: idle | connecting | open | reconnecting | forbidden
 */
export function useChatSocket(roomId, { onMessage, onError, onOpen } = {}) {
  const auth = useAuthStore()
  const status = ref('idle')

  let socket = null
  let attempt = 0
  let timer = null
  let refreshedOnce = false

  function cleanup() {
    clearTimeout(timer)
    timer = null

    if (socket) {
      // 우리가 닫는 연결은 다시 연결하지 않도록 핸들러를 먼저 뗀다
      socket.onopen = socket.onmessage = socket.onclose = null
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
    socket = null

    if (event.code === CLOSE_FORBIDDEN) {
      status.value = 'forbidden'
      return
    }

    if (event.code === CLOSE_UNAUTHORIZED && !refreshedOnce) {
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

    socket.onopen = () => {
      status.value = 'open'
      attempt = 0
      refreshedOnce = false
      onOpen?.()
    }

    socket.onmessage = (event) => {
      let data

      try {
        data = toCamel(JSON.parse(event.data))
      } catch {
        return
      }

      if (data.type === 'chat.message') {
        onMessage?.(data.message, data.clientId)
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
