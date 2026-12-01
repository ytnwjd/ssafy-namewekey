import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

/** 이름이 같은 다른 채널에만 메시지를 보내는 가짜 채널. */
function createFakeChannel() {
  const channels = []

  return class {
    constructor(name) {
      this.name = name
      this.listeners = []
      channels.push(this)
    }

    addEventListener(type, listener) {
      this.listeners.push(listener)
    }

    postMessage(data) {
      channels
        .filter((channel) => channel !== this && channel.name === this.name)
        .forEach((channel) => channel.listeners.forEach((listener) => listener({ data })))
    }
  }
}

/** 탭처럼 모듈을 따로 불러온다. */
async function openTab() {
  vi.resetModules()

  const sync = await import('@/utils/authSync')
  const handlers = { onLogin: vi.fn(), onLogout: vi.fn() }

  sync.listenAuth(handlers)

  return { ...sync, ...handlers }
}

beforeEach(() => vi.stubGlobal('BroadcastChannel', createFakeChannel()))
afterEach(() => vi.unstubAllGlobals())

describe('탭 동기화', () => {
  it('로그인은 다른 탭에만 알린다', async () => {
    const [first, second] = [await openTab(), await openTab()]

    first.announceLogin(7)

    expect(second.onLogin).toHaveBeenCalledExactlyOnceWith(7)
    expect(second.onLogout).not.toHaveBeenCalled()
    expect(first.onLogin).not.toHaveBeenCalled()
  })

  it('로그아웃은 다른 탭에만 알린다', async () => {
    const [first, second] = [await openTab(), await openTab()]

    first.announceLogout()

    expect(second.onLogout).toHaveBeenCalledOnce()
    expect(second.onLogin).not.toHaveBeenCalled()
    expect(first.onLogout).not.toHaveBeenCalled()
  })

  it.each([undefined, null, 'logout', { type: 'other' }])(
    '모르는 메시지 %j은 무시',
    async (data) => {
      const tab = await openTab()

      new BroadcastChannel('wekey-auth').postMessage(data)

      expect(tab.onLogin).not.toHaveBeenCalled()
      expect(tab.onLogout).not.toHaveBeenCalled()
    },
  )

  it('지원하지 않는 브라우저에서도 오류가 나지 않는다', async () => {
    vi.stubGlobal('BroadcastChannel', undefined)

    const tab = await openTab()

    expect(() => tab.announceLogout()).not.toThrow()
  })
})
