import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { h } from 'vue'
import { createMemoryHistory, createRouter, RouterView } from 'vue-router'

import { fetchAllChatRooms, fetchChatRooms, joinChatRoom } from '@/api/chat'
import ChatView from '@/views/chat/ChatView.vue'

import { findAll, mountPage, textOf } from '../helpers/mountPage'

vi.mock('@/api/chat', () => ({
  fetchAllChatRooms: vi.fn(),
  fetchChatRooms: vi.fn(),
  joinChatRoom: vi.fn(),
  markChatRead: vi.fn(),
}))
vi.mock('@/components/chat/ChatRoomPanel.vue', async () => {
  const { h } = await import('vue')
  return {
    default: { props: ['room'], setup: (props) => () => h('section', `${props.room.name} 대화`) },
  }
})
vi.mock('primevue/button', async () => {
  const { h } = await import('vue')
  return {
    default: {
      props: ['label', 'loading', 'disabled'],
      setup: (props) => () => h('button', { disabled: props.disabled }, props.label),
    },
  }
})

const mine = (id, name) => ({ id, name, unreadCount: 0, lastMessage: null, lastMessageAt: null })
const listed = (id, name, isJoined) => ({
  id,
  name,
  roomType: 'topic',
  description: '',
  memberCount: 3,
  isJoined,
})
const flush = () => new Promise((resolve) => setTimeout(resolve))

describe('전체 채팅방에서 참여', () => {
  let router
  let page

  const text = () => textOf(page.root)
  const buttons = (label) =>
    findAll(page.root, (node) => node.tag === 'button' && textOf(node).trim() === label)
  const click = async (label) => {
    buttons(label)[0].props.onClick()
    await flush()
  }

  beforeEach(async () => {
    vi.stubGlobal('window', { addEventListener: vi.fn(), removeEventListener: vi.fn() })
    fetchChatRooms.mockReset().mockResolvedValue([mine(1, '반 전체방')])
    fetchAllChatRooms
      .mockReset()
      .mockResolvedValue([listed(2, '코딩 테스트', false), listed(1, '반 전체방', true)])
    joinChatRoom.mockReset().mockResolvedValue({})

    router = createRouter({
      history: createMemoryHistory(),
      routes: [{ path: '/chat/:roomId(\\d+)?', name: 'chat', component: ChatView }],
    })
    await router.push('/chat')
    page = mountPage({ render: () => h(RouterView) }, (app) => app.use(router))
    await flush()
  })

  afterEach(() => {
    page.unmount()
    vi.unstubAllGlobals()
  })

  it('처음에는 내 채팅방만 보이고, 전체를 눌러야 참여하지 않은 방을 불러온다', async () => {
    expect(text()).not.toContain('코딩 테스트')
    expect(fetchAllChatRooms).not.toHaveBeenCalled()

    await click('전체')

    expect(text()).toContain('코딩 테스트')
    // 참여 버튼은 참여하지 않은 방에만 있다
    expect(buttons('참여')).toHaveLength(1)
    expect(text()).toContain('참여 중')
  })

  it('참여하면 내 채팅방 목록에 넣고 그 방으로 들어간다', async () => {
    await click('전체')
    fetchChatRooms.mockResolvedValue([mine(1, '반 전체방'), mine(2, '코딩 테스트')])

    await click('참여')
    await flush()

    expect(joinChatRoom).toHaveBeenCalledExactlyOnceWith(2)
    expect(router.currentRoute.value.fullPath).toBe('/chat/2')
    expect(text()).toContain('코딩 테스트 대화')
  })

  it('참여에 실패하면 이유를 보여 주고 목록에 남는다', async () => {
    joinChatRoom.mockRejectedValue(new Error('닫힌 채팅방이라 참여할 수 없어요.'))
    await click('전체')

    await click('참여')

    expect(text()).toContain('닫힌 채팅방이라 참여할 수 없어요.')
    expect(router.currentRoute.value.fullPath).toBe('/chat')
    expect(buttons('참여')[0].props.disabled).toBe(false)
  })
})
