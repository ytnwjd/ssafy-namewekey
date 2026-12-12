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
