import client from '@/api/client'

/** 내 채팅방 목록. 최근 메시지가 있는 방부터. */
export function fetchChatRooms({ signal } = {}) {
  return client.get('/chat-rooms/', { params: { tab: 'mine' }, signal })
}

/** 이전 메시지. 최근순 30개씩, cursor는 앞 응답의 next에서 꺼낸 값. */
export function fetchChatMessages(roomId, { cursor, signal } = {}) {
  return client.get(`/chat-rooms/${roomId}/messages/`, {
    params: cursor ? { cursor } : {},
    signal,
  })
}

/** 읽음 처리. messageId까지 읽었다고 기록하고 { unreadCount }를 받는다. */
export function markChatRead(roomId, messageId) {
  return client.put(`/chat-rooms/${roomId}/read/`, { messageId })
}
