import { createPinia } from 'pinia'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { h } from 'vue'
import { createMemoryHistory, createRouter } from 'vue-router'

import { addChatReaction, fetchChatMessages, removeChatReaction } from '@/api/chat'
import ChatRoomPanel from '@/components/chat/ChatRoomPanel.vue'
import { useAuthStore } from '@/stores/auth'

import { findAll, mountPage, textOf } from '../helpers/mountPage'

const socket = vi.hoisted(() => ({ handlers: null }))
const picker = vi.hoisted(() => ({ select: null }))
const toast = vi.hoisted(() => ({ add: vi.fn() }))

vi.mock('@/api/chat', () => ({
  addChatReaction: vi.fn(),
  fetchChatMessages: vi.fn(),
  removeChatReaction: vi.fn(),
}))
vi.mock('@/composables/useChatSocket', async () => {
  const { ref } = await import('vue')
  return {
    useChatSocket: (roomId, handlers) => {
      socket.handlers = handlers
      return { status: ref('open'), send: vi.fn() }
    },
  }
})
vi.mock('primevue/usetoast', () => ({ useToast: () => toast }))
vi.mock('primevue/button', async () => {
  const { h } = await import('vue')
  return {
    default: {
      setup:
        (props, { slots }) =>
        () =>
          h('button', slots.default?.()),
    },
  }
})
// 선택 창은 항상 열린 것으로 그린다
vi.mock('primevue/popover', async () => {
  const { h } = await import('vue')
  return {
    default: {
      setup:
        (props, { slots }) =>
        () =>
          h('div', slots.default?.()),
    },
  }
})

vi.mock('@/components/chat/EmojiPicker.vue', async () => {
  const { h } = await import('vue')
  return {
    default: {
      emits: ['select'],
      setup: (props, { emit }) => {
        picker.select = (emoji) => emit('select', emoji)
        return () => h('div')
      },
    },
  }
})

const ME = 1
const message = (id, fields = {}) => ({
  id,
  roomId: 7,
  messageType: 'text',
  content: `메시지 ${id}`,
  isHidden: false,
  isDeleted: false,
  sender: { id: 2, name: '박준호', profileImage: '' },
  createdAt: '2026-12-23T10:00:00+09:00',
  reactions: [],
  ...fields,
})
const flush = () => new Promise((resolve) => setTimeout(resolve))

describe('메시지 이모티콘', () => {
  let page

  const byClass = (name) =>
    findAll(
      page.root,
      (node) => node.tag === 'button' && String(node.props.class ?? '').split(' ')[0] === name,
    )
  const chips = () => byClass('chip').map((node) => textOf(node).replace(/\s+/g, ''))

  async function open(messages) {
    fetchChatMessages.mockResolvedValue({ results: messages, next: null })
    const pinia = createPinia()
    useAuthStore(pinia).setUser({ id: ME, name: '유수정' })
    const router = createRouter({
      history: createMemoryHistory(),
      routes: [{ path: '/chat', name: 'chat', component: {} }],
    })
    page = mountPage(
      { render: () => h(ChatRoomPanel, { room: { id: 7, name: '반 전체방' } }) },
      (app) => app.use(pinia).use(router),
    )
    await flush()
  }

  beforeEach(() => {
    vi.stubGlobal('document', { addEventListener: vi.fn(), removeEventListener: vi.fn() })
    addChatReaction.mockReset().mockResolvedValue({})
    removeChatReaction.mockReset().mockResolvedValue({})
    toast.add.mockReset()
  })

  afterEach(() => {
    page.unmount()
    vi.unstubAllGlobals()
  })

  it('고르면 서버에 달고 개수를 보여 준다. 알림이 또 와도 한 번만 센다', async () => {
    await open([message(1, { reactions: [{ emoji: '👍', userIds: [2] }] })])

    picker.select('👍')
    await flush()
    socket.handlers.onReaction({ messageId: 1, emoji: '👍', userId: ME, added: true })
    await flush()

    expect(addChatReaction).toHaveBeenCalledExactlyOnceWith(1, '👍')
    expect(chips()).toEqual(['👍2'])
    expect(byClass('chip')[0].props['aria-pressed']).toBe(true)
  })

  it('내가 단 것을 다시 누르면 뗀다', async () => {
    await open([message(1, { reactions: [{ emoji: '👍', userIds: [ME] }] })])

    byClass('chip')[0].props.onClick()
    await flush()

    expect(removeChatReaction).toHaveBeenCalledExactlyOnceWith(1, '👍')
    expect(chips()).toEqual([])
  })

  it('다른 사람이 단 것이 바로 보인다', async () => {
    await open([message(1)])

    socket.handlers.onReaction({ messageId: 1, emoji: '🔥', userId: 3, added: true })
    await flush()

    expect(chips()).toEqual(['🔥1'])
    expect(byClass('chip')[0].props['aria-pressed']).toBe(false)
  })

  it('10개를 달면 새 이모티콘은 막고, 이미 단 것은 뗄 수 있다', async () => {
    const emojis = ['👍', '❤️', '😂', '😮', '😢', '😭', '😡', '😍', '🤔', '👀']
    const full = emojis.map((emoji) => ({ emoji, userIds: [ME] }))
    await open([message(1, { reactions: full })])

    expect(textOf(page.root)).toContain('10/10')
    picker.select('☕')
    picker.select('👍')
    await flush()

    expect(addChatReaction).not.toHaveBeenCalled()
    expect(removeChatReaction).toHaveBeenCalledExactlyOnceWith(1, '👍')
    expect(textOf(page.root)).toContain('9/10')
  })

  it('연달아 눌러도 한 번만 보내고, 실패하면 달지 않고 이유를 알린다', async () => {
    addChatReaction.mockRejectedValue(new Error('서버에 연결할 수 없어요.'))
    await open([message(1)])

    picker.select('👍')
    picker.select('👍')
    await flush()

    expect(addChatReaction).toHaveBeenCalledOnce()
    expect(chips()).toEqual([])
    expect(toast.add).toHaveBeenCalledWith(
      expect.objectContaining({ summary: '서버에 연결할 수 없어요.' }),
    )
  })

  describe('같은 계정의 다른 연결과 응답 순서가 엇갈릴 때', () => {
    // 응답을 테스트가 정한 때에 돌려준다
    const delayed = () => {
      let resolve
      const promise = new Promise((done) => {
        resolve = done
      })
      return { promise, resolve: () => resolve({}) }
    }

    it('단 응답이 늦게 와도, 그사이 다른 연결에서 뗀 것을 다시 보여 주지 않는다', async () => {
      const response = delayed()
      addChatReaction.mockReturnValue(response.promise)
      await open([message(1)])

      picker.select('👍')
      await flush()
      // 내 요청의 알림, 이어서 다른 탭에서 뗀 알림이 응답보다 먼저 온다
      socket.handlers.onReaction({ messageId: 1, emoji: '👍', userId: ME, added: true })
      socket.handlers.onReaction({ messageId: 1, emoji: '👍', userId: ME, added: false })
      await flush()
      response.resolve()
      await flush()

      expect(chips()).toEqual([])
    })

    it('뗀 응답이 늦게 와도, 그사이 다른 연결에서 다시 단 것을 지우지 않는다', async () => {
      const response = delayed()
      removeChatReaction.mockReturnValue(response.promise)
      await open([message(1, { reactions: [{ emoji: '👍', userIds: [ME] }] })])

      byClass('chip')[0].props.onClick()
      await flush()
      socket.handlers.onReaction({ messageId: 1, emoji: '👍', userId: ME, added: false })
      socket.handlers.onReaction({ messageId: 1, emoji: '👍', userId: ME, added: true })
      await flush()
      response.resolve()
      await flush()

      expect(chips()).toEqual(['👍1'])
    })

    it('알림이 오지 않으면 응답대로 반영하고, 늦게 온 내 알림은 한 번만 센다', async () => {
      await open([message(1)])

      picker.select('👍')
      await flush()

      expect(chips()).toEqual(['👍1'])

      socket.handlers.onReaction({ messageId: 1, emoji: '👍', userId: ME, added: true })
      await flush()

      expect(chips()).toEqual(['👍1'])
    })
  })

  it('안내 · 숨긴 · 삭제된 메시지에는 버튼이 없다', async () => {
    await open([
      message(3, { messageType: 'system' }),
      message(2, { isHidden: true, content: null }),
      message(1, { isDeleted: true, content: null }),
    ])

    expect(byClass('add')).toHaveLength(0)
  })
})
