/** 채팅 메시지 이모티콘 반응. reactions: [{ emoji, userIds }], 먼저 달린 이모티콘부터. */

// 달 수 있는 이모티콘. 서버의 REACTION_EMOJIS(backend/apps/chat/serializers.py)와 같게 둔다
export const REACTION_EMOJIS = [
  { emoji: '👍', label: '좋아요' },
  { emoji: '❤️', label: '하트' },
  { emoji: '😂', label: '웃겨요' },
  { emoji: '😮', label: '놀라요' },
  { emoji: '😢', label: '슬퍼요' },
  { emoji: '😭', label: '엉엉' },
  { emoji: '😡', label: '화나요' },
  { emoji: '😍', label: '반했어요' },
  { emoji: '🤔', label: '생각 중' },
  { emoji: '👀', label: '보고 있어요' },
  { emoji: '🎉', label: '축하해요' },
  { emoji: '👏', label: '박수' },
  { emoji: '🙏', label: '부탁해요' },
  { emoji: '💪', label: '힘내요' },
  { emoji: '🔥', label: '불꽃' },
  { emoji: '💯', label: '백점' },
  { emoji: '✅', label: '확인' },
  { emoji: '🚀', label: '로켓' },
  { emoji: '🍀', label: '행운' },
  { emoji: '☕', label: '커피' },
]

// 한 사람이 한 메시지에 달 수 있는 이모티콘 종류. 서버의 REACTION_MAX와 같다
export const REACTION_MAX = 10

const LABELS = new Map(REACTION_EMOJIS.map(({ emoji, label }) => [emoji, label]))

/** 화면 읽기 프로그램이 읽을 이름. */
export function reactionLabel(emoji) {
  return LABELS.get(emoji) ?? emoji
}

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
