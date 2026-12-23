import { onScopeDispose, ref } from 'vue'

import { fetchChatMessages } from '@/api/chat'
import { cursorOf, mergeMessages } from '@/utils/chat'
import { applyReaction } from '@/utils/chatReactions'

/**
 * 채팅방 하나의 메시지 목록. 오래된 것부터 쌓는다.
 *
 * - loadLatest: 최근 30개. keepOlder면 이미 받은 메시지에 합친다 (다시 연결된 뒤 빈 곳 채우기)
 * - loadOlder: cursor로 이전 30개를 위에 붙인다
 * - add: WebSocket으로 받은 메시지를 넣는다
 * - react: 한 사람이 단 · 뗀 이모티콘을 반영한다
 *
 * 방이 바뀌거나 화면을 떠나면 진행 중인 요청을 취소하고, 늦게 온 응답은 버린다.
 */
export function useChatMessages(roomId) {
  const messages = ref([])
  const nextCursor = ref(null)
  const isLoading = ref(false)
  const isLoadingOlder = ref(false)
  // 처음 불러오기 실패는 목록 자리에, 이전 메시지 실패는 더 보기 버튼 옆에 보인다
  const loadError = ref(null)
  const olderError = ref('')

  let latestRequest = 0
  // 방을 바꿀 때마다 올린다. 이전 방에 보낸 요청의 응답을 가려낸다
  let generation = 0
  let latestController = null
  let olderController = null

  function cancel() {
    latestController?.abort()
    olderController?.abort()
    latestController = olderController = null
  }

  /** 방을 바꿀 때 비운다. */
  function reset() {
    cancel()
    generation += 1
    latestRequest += 1
    messages.value = []
    nextCursor.value = null
    isLoading.value = false
    isLoadingOlder.value = false
    loadError.value = null
    olderError.value = ''
  }

  /** 최근 메시지를 불러온다. 반영했으면 true (늦게 왔거나 실패하면 false). */
  async function loadLatest({ keepOlder = false } = {}) {
    latestController?.abort()
    latestController = new AbortController()
    const request = ++latestRequest
    const id = roomId.value

    if (!keepOlder) {
      isLoading.value = true
      loadError.value = null
    }

    try {
      const page = await fetchChatMessages(id, { signal: latestController.signal })

      if (request !== latestRequest) {
        return false
      }

      // 서버는 최근순으로 주므로 뒤집어서 아래로 쌓는다
      const latest = [...page.results].reverse()

      if (keepOlder) {
        messages.value = mergeMessages(messages.value, latest)
      } else {
        messages.value = latest
        nextCursor.value = cursorOf(page.next)
      }

      return true
    } catch (failure) {
      // 빈 곳 채우기는 실패해도 이미 보이는 대화를 가리지 않는다
      if (request === latestRequest && failure.code !== 'REQUEST_CANCELED' && !keepOlder) {
        loadError.value = failure
      }

      return false
    } finally {
      if (request === latestRequest) {
        isLoading.value = false
      }
    }
  }

  /** 이전 메시지를 붙인다. 붙였으면 true. */
  async function loadOlder() {
    if (!nextCursor.value || isLoadingOlder.value) {
      return false
    }

    olderController = new AbortController()
    const current = generation
    isLoadingOlder.value = true
    olderError.value = ''

    try {
      const page = await fetchChatMessages(roomId.value, {
        cursor: nextCursor.value,
        signal: olderController.signal,
      })

      // 그 사이 방이 바뀌었으면 버린다
      if (current !== generation) {
        return false
      }

      messages.value = mergeMessages(messages.value, page.results)
      nextCursor.value = cursorOf(page.next)

      return true
    } catch (failure) {
      if (failure.code !== 'REQUEST_CANCELED') {
        olderError.value = failure.message
      }

      return false
    } finally {
      isLoadingOlder.value = false
    }
  }

  /** 새 메시지 하나. 같은 id가 두 번 와도 한 번만 남는다. */
  function add(message) {
    messages.value = mergeMessages(messages.value, [message])
  }

  /** { messageId, emoji, userId, added }를 반영한다. 아직 안 불러온 메시지면 넘어간다. */
  function react(change) {
    messages.value = messages.value.map((message) =>
      message.id === change.messageId
        ? { ...message, reactions: applyReaction(message.reactions ?? [], change) }
        : message,
    )
  }

  // 컴포넌트가 사라지면(scope 종료) 진행 중인 요청을 취소한다
  onScopeDispose(cancel)

  return {
    messages,
    nextCursor,
    isLoading,
    isLoadingOlder,
    loadError,
    olderError,
    reset,
    loadLatest,
    loadOlder,
    add,
    react,
  }
}
