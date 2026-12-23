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
      routes: [
        { path: '/chat/:roomId(\\d+)?', name: 'chat', component: ChatView },
        { path: '/wiki', name: 'wiki', component: { render: () => null } },
      ],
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

  it('참여한 뒤 목록 조회가 실패하면 미참여로 안내하지 않고, 다시 시도하면 방이 열린다', async () => {
    await click('전체')
    fetchChatRooms.mockRejectedValue(new Error('서버에 연결할 수 없어요.'))

    await click('참여')
    await flush()

    expect(text()).toContain('채팅방에 참여했어요. 그런데 목록을 불러오지 못했어요.')
    expect(text()).not.toContain('참여 중인 채팅방이 아니에요.')

    // 또 실패해도 안내가 그대로 남는다
    await click('다시 시도')
    expect(text()).toContain('채팅방에 참여했어요. 그런데 목록을 불러오지 못했어요.')

    fetchChatRooms.mockResolvedValue([mine(1, '반 전체방'), mine(2, '코딩 테스트')])
    await click('다시 시도')

    // 참여 요청은 다시 보내지 않고 목록만 다시 불러온다
    expect(joinChatRoom).toHaveBeenCalledOnce()
    expect(text()).toContain('코딩 테스트 대화')
    expect(text()).not.toContain('목록을 불러오지 못했어요.')
  })

  it('참여한 뒤 목록을 불러오는 중에 화면을 떠나면 그 방으로 이동하지 않는다', async () => {
    await click('전체')
    // 화면을 떠나 요청이 취소될 때까지 응답하지 않는다
    fetchChatRooms.mockImplementation(
      ({ signal }) =>
        new Promise((_, reject) => {
          signal.addEventListener('abort', () =>
            reject(Object.assign(new Error('취소'), { code: 'REQUEST_CANCELED' })),
          )
        }),
    )

    await click('참여')
    await router.push('/wiki')
    await flush()

    expect(joinChatRoom).toHaveBeenCalledExactlyOnceWith(2)
    expect(router.currentRoute.value.fullPath).toBe('/wiki')
  })

  it('목록 조회에 성공했는데 내 방이 아니면 미참여로 안내한다', async () => {
    await router.push('/chat/2')
    await flush()

    expect(text()).toContain('참여 중인 채팅방이 아니에요.')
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
