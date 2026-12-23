/** 채팅 메시지 이모티콘 반응. reactions: [{ emoji, userIds }], 먼저 달린 이모티콘부터. */

// 한 사람이 한 메시지에 달 수 있는 이모티콘 종류. 서버의 REACTION_MAX와 같다
export const REACTION_MAX = 10

/** 숨긴 · 삭제된 메시지와 안내 메시지에는 달 수 없다. */
export function canReact(message) {
  return message.messageType !== 'system' && !message.isHidden && !message.isDeleted
}

/** 내가 단 이모티콘들. */
export function myReactions(reactions, userId) {
  return reactions.filter((item) => item.userIds.includes(userId)).map((item) => item.emoji)
}

/**
 * 한 사람이 달거나 뗀 것을 반영한 새 목록.
 * 내 요청의 응답과 WebSocket 알림이 둘 다 와도 결과가 같다.
 */
export function applyReaction(reactions, { emoji, userId, added }) {
  const current = reactions.find((item) => item.emoji === emoji)

  if (!current) {
    return added ? [...reactions, { emoji, userIds: [userId] }] : reactions
  }

  const others = current.userIds.filter((id) => id !== userId)
  const userIds = added ? [...others, userId] : others

  return reactions
    .map((item) => (item === current ? { ...item, userIds } : item))
    .filter((item) => item.userIds.length)
}
