import { describe, expect, it } from 'vitest'

import {
  applyReaction,
  canReact,
  myReactions,
  REACTION_EMOJIS,
  reactionLabel,
} from '@/utils/chatReactions'

const reactions = [
  { emoji: '👍', userIds: [1, 2] },
  { emoji: '🔥', userIds: [2] },
]

describe('applyReaction', () => {
  it('처음 달린 이모티콘은 맨 뒤에 붙고, 있던 것에는 사람만 더한다', () => {
    expect(applyReaction([], { emoji: '👍', userId: 1, added: true })).toEqual([
      { emoji: '👍', userIds: [1] },
    ])
    expect(applyReaction(reactions, { emoji: '🔥', userId: 1, added: true })).toEqual([
      reactions[0],
      { emoji: '🔥', userIds: [2, 1] },
    ])
  })

  it('떼면 그 사람만 빠지고, 아무도 없으면 이모티콘도 사라진다', () => {
    expect(applyReaction(reactions, { emoji: '👍', userId: 1, added: false })[0].userIds).toEqual([
      2,
    ])
    expect(applyReaction(reactions, { emoji: '🔥', userId: 2, added: false })).toEqual([
      reactions[0],
    ])
  })

  it('응답과 WebSocket 알림이 둘 다 와도 한 번만 센다', () => {
    const change = { emoji: '🔥', userId: 1, added: true }
    const once = applyReaction(reactions, change)

    expect(applyReaction(once, change)).toEqual(once)
    expect(applyReaction(reactions, { emoji: '☕', userId: 1, added: false })).toEqual(reactions)
  })
})

it('내가 단 이모티콘만 고른다', () => {
  expect(myReactions(reactions, 1)).toEqual(['👍'])
  expect(myReactions(reactions, 2)).toEqual(['👍', '🔥'])
})

it('안내 · 숨긴 · 삭제된 메시지에는 달 수 없다', () => {
  expect(canReact({ messageType: 'text' })).toBe(true)
  expect(canReact({ messageType: 'system' })).toBe(false)
  expect(canReact({ messageType: 'text', isHidden: true })).toBe(false)
  expect(canReact({ messageType: 'text', isDeleted: true })).toBe(false)
})

it('이모티콘마다 겹치지 않는 이름이 있다', () => {
  expect(new Set(REACTION_EMOJIS.map((item) => item.label)).size).toBe(REACTION_EMOJIS.length)
  expect(reactionLabel('👍')).toBe('좋아요')
})
