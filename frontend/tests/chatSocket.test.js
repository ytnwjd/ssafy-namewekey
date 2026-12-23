import { createPinia, setActivePinia } from 'pinia'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { effectScope, ref } from 'vue'

import { refreshAccessToken } from '@/api/client'
import { READY_TIMEOUT, useChatSocket } from '@/composables/useChatSocket'
import { useAuthStore } from '@/stores/auth'

vi.mock('@/api/client', () => ({
  refreshAccessToken: vi.fn(),
  toCamel: (value) => value,
}))

// 서버처럼 거절할 때도 먼저 열리고(onopen) 바로 닫히는 가짜 WebSocket
class FakeSocket {
  static all = []

  constructor(url) {
    this.url = url
    this.sent = []
    FakeSocket.all.push(this)
  }

  send(data) {
    this.sent.push(data)
  }

  close() {}

  open() {
    this.onopen?.()
  }

  ready() {
    this.onmessage?.({ data: JSON.stringify({ type: 'chat.ready' }) })
  }

  closeWith(code) {
    this.onclose?.({ code })
  }
}

const latest = () => FakeSocket.all.at(-1)
// 토큰 재발급(await)이 끝날 때까지 기다린다. setTimeout은 가짜라 microtask만 비운다
const flush = async () => {
  for (let i = 0; i < 5; i += 1) await Promise.resolve()
}

let scope
let socket
let onOpen
let onReaction

beforeEach(() => {
  vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] })
  vi.stubGlobal('WebSocket', FakeSocket)
  // 재연결 간격을 흩뜨리지 않고 그 단계의 최대값으로 (Math.random() → 거의 1)
  vi.spyOn(Math, 'random').mockReturnValue(0.9999999)
  vi.stubGlobal('window', { location: { protocol: 'https:', host: 'wekey.test' } })
  FakeSocket.all = []
  setActivePinia(createPinia())
  useAuthStore().setAccessToken('old-token')
  vi.mocked(refreshAccessToken).mockReset()
  onOpen = vi.fn()
  onReaction = vi.fn()
  scope = effectScope()
  socket = scope.run(() => useChatSocket(ref(7), { onOpen, onReaction }))
})

afterEach(() => {
  scope.stop()
  vi.useRealTimers()
  vi.unstubAllGlobals()
  vi.restoreAllMocks()
})

// 거절된 연결: 열리고 바로 닫힌다 (chat.ready 없음)
function reject(code) {
  latest().open()
  latest().closeWith(code)
}

describe('연결 성공', () => {
  it('onopen만으로는 열린 것으로 보지 않고 chat.ready를 받아야 open이다', () => {
    latest().open()
    expect(socket.status.value).toBe('connecting')
    expect(socket.send('안녕', 'c1')).toBe(false)

    latest().ready()

    expect(socket.status.value).toBe('open')
    expect(onOpen).toHaveBeenCalledOnce()
    expect(socket.send('안녕', 'c1')).toBe(true)
  })
})

it('이모티콘 변경 알림을 넘겨준다', () => {
  const change = { type: 'chat.reaction', messageId: 3, emoji: '👍', userId: 2, added: true }
  latest().open()
  latest().ready()

  latest().onmessage({ data: JSON.stringify(change) })

  expect(onReaction).toHaveBeenCalledExactlyOnceWith(change)
})

describe('chat.ready를 못 받을 때', () => {
  it('열렸지만 chat.ready가 안 오면 (옛 서버) 끊고 다시 연결한다', () => {
    const first = latest()
    first.close = vi.fn()
    first.open()

    vi.advanceTimersByTime(READY_TIMEOUT - 1)
    expect(socket.status.value).toBe('connecting')
    vi.advanceTimersByTime(1)

    expect(first.close).toHaveBeenCalledOnce()
    expect(socket.status.value).toBe('reconnecting')
    expect(socket.send('안녕', 'c1')).toBe(false)
    // 우리가 닫은 연결의 onclose는 다시 연결을 또 걸지 않는다
    expect(first.onclose).toBeNull()

    vi.advanceTimersByTime(1000)
    expect(FakeSocket.all).toHaveLength(2)
    // 새 서버로 바뀌어 chat.ready가 오면 연결된다
    latest().open()
    latest().ready()
    expect(socket.status.value).toBe('open')
    expect(onOpen).toHaveBeenCalledOnce()
  })

  it('chat.ready를 받은 뒤에는 시간이 지나도 끊지 않는다', () => {
    latest().close = vi.fn()
    latest().open()
    latest().ready()

    vi.advanceTimersByTime(READY_TIMEOUT * 3)

    expect(latest().close).not.toHaveBeenCalled()
    expect(FakeSocket.all).toHaveLength(1)
    expect(socket.status.value).toBe('open')
  })

  it('계속 chat.ready가 안 오면 간격을 늘려 가며 다시 연결한다', () => {
    latest().open()
    vi.advanceTimersByTime(READY_TIMEOUT)
    vi.advanceTimersByTime(1000)
    latest().open()
    vi.advanceTimersByTime(READY_TIMEOUT)

    vi.advanceTimersByTime(1999)
    expect(FakeSocket.all).toHaveLength(2)
    vi.advanceTimersByTime(1)
    expect(FakeSocket.all).toHaveLength(3)
  })
})

describe('토큰 만료 (4401)', () => {
  it('토큰을 한 번 새로 받아 다시 연결한다', async () => {
    vi.mocked(refreshAccessToken).mockImplementation(async () => {
      useAuthStore().setAccessToken('new-token')
    })

    reject(4401)
    await flush()

    expect(refreshAccessToken).toHaveBeenCalledOnce()
    expect(FakeSocket.all).toHaveLength(2)
    expect(latest().url).toContain('new-token')
  })

  it('새 토큰으로도 거절되면 반복하지 않고 멈춘다', async () => {
    vi.mocked(refreshAccessToken).mockResolvedValue()

    reject(4401)
    await flush()
    reject(4401)
    await flush()
    vi.advanceTimersByTime(60_000)

    expect(refreshAccessToken).toHaveBeenCalledOnce()
    expect(FakeSocket.all).toHaveLength(2)
    expect(socket.status.value).toBe('unauthorized')
  })

  it('연결된 뒤 다시 만료되면 또 한 번 새로 받는다', async () => {
    vi.mocked(refreshAccessToken).mockResolvedValue()

    reject(4401)
    await flush()
    latest().open()
    latest().ready()
    latest().closeWith(4401)
    await flush()

    expect(refreshAccessToken).toHaveBeenCalledTimes(2)
    expect(FakeSocket.all).toHaveLength(3)
  })
})

describe('그 밖의 끊김', () => {
  it('열리자마자 끊기기를 반복하면 간격이 1초에서 늘어난다', () => {
    const waits = []

    for (let i = 0; i < 4; i += 1) {
      const before = FakeSocket.all.length
      reject(1011)
      let waited = 0
      while (FakeSocket.all.length === before) {
        vi.advanceTimersByTime(500)
        waited += 500
      }
      waits.push(waited)
    }

    expect(waits).toEqual([1000, 2000, 4000, 8000])
    expect(socket.status.value).toBe('reconnecting')
  })

  it('chat.ready를 받으면 간격이 다시 1초부터다', () => {
    reject(1011)
    vi.advanceTimersByTime(1000)
    reject(1011)
    vi.advanceTimersByTime(2000)
    latest().open()
    latest().ready()

    latest().closeWith(1006)
    vi.advanceTimersByTime(999)
    expect(FakeSocket.all).toHaveLength(3)
    vi.advanceTimersByTime(1)
    expect(FakeSocket.all).toHaveLength(4)
  })

  it('권한이 없으면(4403) 다시 연결하지 않는다', () => {
    reject(4403)
    vi.advanceTimersByTime(60_000)

    expect(FakeSocket.all).toHaveLength(1)
    expect(socket.status.value).toBe('forbidden')
  })
})
