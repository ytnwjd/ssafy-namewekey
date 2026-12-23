import client from '@/api/client'

/** 내 채팅방 목록. 최근 메시지가 있는 방부터. */
export function fetchChatRooms({ signal } = {}) {
  return client.get('/chat-rooms/', { params: { tab: 'mine' }, signal })
}

/** 우리 반의 열린 채팅방 전체. 참여하지 않은 방(isJoined: false)도 있다. */
export function fetchAllChatRooms({ signal } = {}) {
  return client.get('/chat-rooms/', { params: { tab: 'all' }, signal })
}

/** 채팅방 참여. 이미 참여 중이어도 성공한다. */
export function joinChatRoom(roomId) {
  return client.post(`/chat-rooms/${roomId}/members/`)
}

/** 이전 메시지. 최근순 30개씩, cursor는 앞 응답의 next에서 꺼낸 값. */
export function fetchChatMessages(roomId, { cursor, signal } = {}) {
  return client.get(`/chat-rooms/${roomId}/messages/`, {
    params: cursor ? { cursor } : {},
    signal,
  })
}

/** 메시지에 이모티콘을 단다. 이미 달았어도 성공한다. */
export function addChatReaction(messageId, emoji) {
  return client.post(`/chat-messages/${messageId}/reactions/`, { emoji })
}

/** 단 이모티콘을 뗀다. */
export function removeChatReaction(messageId, emoji) {
  return client.delete(`/chat-messages/${messageId}/reactions/`, { params: { emoji } })
}

/** 읽음 처리. messageId까지 읽었다고 기록하고 { unreadCount }를 받는다. */
export function markChatRead(roomId, messageId) {
  return client.put(`/chat-rooms/${roomId}/read/`, { messageId })
}
