import axios, { AxiosError } from 'axios'
import { createPinia, setActivePinia } from 'pinia'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import client, { setAuthHandlers } from '@/api/client'
import { useAuthStore } from '@/stores/auth'
import { announceLogin, announceLogout } from '@/utils/authSync'

vi.mock('@/utils/authSync')

const REFRESH = '/api/v1/auth/token/refresh/'
const LOGIN = '/auth/login/'
const LOGOUT = '/auth/logout/'
const ME = '/users/me/'
const USER = { id: 1, name: '김싸피', status: 'approved', class: { id: 1, name: '16기 대전 5반' } }
const ok = (data) => ({ status: 200, data: { code: 'SUCCESS', message: null, data } })
const fail = (status, code) => ({ status, data: { code, message: code, data: null } })
const unauthorized = () => fail(401, 'TOKEN_INVALID')

let auth
let calls
let routes

/** 서버 대신 routes[url]()의 결과를 돌려주는 가짜 adapter. */
async function fakeAdapter(config) {
  calls.push(config.url)
  const { status, data } = await routes[config.url](config)
  const response = { status, data, config, headers: {} }

  if (status < 400) {
    return response
  }

  throw new AxiosError('실패', undefined, config, null, response)
}

const count = (url) => calls.filter((call) => call === url).length

/** 실제 브라우저처럼 먼저 잡은 작업이 끝나야 다음 작업을 시작하는 잠금. */
function createLocks() {
  let last = Promise.resolve()

  return {
    request: (name, run) => {
      const result = last.then(run)

      last = result.catch(() => {})

      return result
    },
  }
}

beforeEach(() => {
  vi.clearAllMocks()
  vi.stubGlobal('navigator', { locks: createLocks() })
  setActivePinia(createPinia())
  auth = useAuthStore()

  setAuthHandlers({
    getAccessToken: () => auth.accessToken,
    onTokenRefreshed: auth.setAccessToken,
    onSessionExpired: auth.expire,
  })

  calls = []
  axios.defaults.adapter = fakeAdapter
  client.defaults.adapter = fakeAdapter
})

afterEach(() => vi.unstubAllGlobals())

describe('로그인', () => {
  it('토큰과 사용자를 저장하고 만료 안내를 지운다', async () => {
    routes = { [LOGIN]: () => ok({ access: 'a', user: USER }) }
    auth.isExpired = true
    await auth.login({ email: 'a@b.c', password: 'pw' })

    expect(auth.user).toEqual(USER)
    expect(auth.isApproved).toBe(true)
    expect(auth.isReady).toBe(true)
    expect(auth.isExpired).toBe(false)
  })

  it('실패하면 재발급하지 않고 비로그인으로 남는다', async () => {
    routes = { [LOGIN]: () => fail(401, 'LOGIN_FAILED') }

    await expect(auth.login({ email: 'a@b.c', password: 'x' })).rejects.toMatchObject({
      code: 'LOGIN_FAILED',
    })

    expect(auth.isLoggedIn).toBe(false)
    expect(calls).toEqual([LOGIN])
  })

  it.each(['pending', 'rejected'])('%s 사용자는 로그인됐지만 승인 전이다', async (status) => {
    routes = { [LOGIN]: () => ok({ access: 'a', user: { ...USER, status } }) }
    await auth.login({ email: 'a@b.c', password: 'pw' })

    expect(auth.isLoggedIn).toBe(true)
    expect(auth.isApproved).toBe(false)
  })
})

describe('로그아웃', () => {
  beforeEach(() => {
    auth.setAccessToken('old')
    auth.setUser(USER)
  })

  it('서버에서 폐기한 뒤 로그인 상태를 지운다', async () => {
    routes = { [LOGOUT]: () => ok(null) }
    await auth.logout()

    expect(auth.isLoggedIn).toBe(false)
    expect(auth.accessToken).toBeNull()
    expect(auth.isExpired).toBe(false)
  })

  it('서버 오류면 로그인 상태를 유지한다', async () => {
    routes = { [LOGOUT]: () => fail(500, 'INTERNAL_ERROR') }

    await expect(auth.logout()).rejects.toMatchObject({ status: 500 })
    expect(auth.isLoggedIn).toBe(true)
  })

  it('access만 만료됐으면 재발급한 뒤 다시 로그아웃한다', async () => {
    routes = {
      [LOGOUT]: (config) =>
        config.headers.get('Authorization') === 'Bearer new' ? ok(null) : unauthorized(),
      [REFRESH]: () => ok({ access: 'new' }),
    }

    await auth.logout()

    expect(calls).toEqual([LOGOUT, REFRESH, LOGOUT])
    expect(auth.isLoggedIn).toBe(false)
  })

  it('refresh도 만료됐으면 로그아웃된 것으로 본다', async () => {
    routes = { [LOGOUT]: unauthorized, [REFRESH]: unauthorized }
    await auth.logout()

    expect(auth.isLoggedIn).toBe(false)
  })

  it('재발급이 서버 오류면 로그인 상태를 유지한다', async () => {
    routes = { [LOGOUT]: unauthorized, [REFRESH]: () => fail(500, 'INTERNAL_ERROR') }

    await expect(auth.logout()).rejects.toMatchObject({ status: 500 })
    expect(auth.isLoggedIn).toBe(true)
  })

  it('진행 중인 재발급이 끝난 뒤에 보낸다', async () => {
    let finishRefresh

    routes = {
      '/x/': (config) =>
        config.headers.get('Authorization') === 'Bearer new' ? ok(null) : unauthorized(),
      [REFRESH]: () => new Promise((resolve) => (finishRefresh = resolve)),
      [LOGOUT]: () => ok(null),
    }

    const request = client.get('/x/')

    await vi.waitFor(() => expect(count(REFRESH)).toBe(1))

    const logout = auth.logout()

    await new Promise((resolve) => setTimeout(resolve))

    expect(count(LOGOUT)).toBe(0)

    finishRefresh(ok({ access: 'new' }))
    await Promise.all([request, logout])

    expect(count(LOGOUT)).toBe(1)
    expect(auth.isLoggedIn).toBe(false)
  })
})

describe('복구', () => {
  it('토큰과 내 정보를 되찾는다', async () => {
    routes = { [REFRESH]: () => ok({ access: 'new' }), [ME]: () => ok(USER) }
    await auth.restore()

    expect(auth.isApproved).toBe(true)
    expect(auth.isReady).toBe(true)
  })

  it('동시에 불러도 한 번만 확인하고, 확인한 뒤에는 다시 묻지 않는다', async () => {
    routes = { [REFRESH]: () => ok({ access: 'new' }), [ME]: () => ok(USER) }
    await Promise.all([auth.restore(), auth.restore()])
    await auth.restore()

    expect(calls).toEqual([REFRESH, ME])
  })

  it('쿠키가 없으면 비로그인으로 시작하고 만료 안내는 하지 않는다', async () => {
    routes = { [REFRESH]: unauthorized }
    await auth.restore()

    expect(auth.isLoggedIn).toBe(false)
    expect(auth.isReady).toBe(true)
    expect(auth.isExpired).toBe(false)
  })

  it('내 정보가 401이면 비로그인으로 시작한다', async () => {
    routes = { [REFRESH]: () => ok({ access: 'new' }), [ME]: unauthorized }
    await auth.restore()

    expect(auth.accessToken).toBeNull()
    expect(auth.isReady).toBe(true)
  })

  it.each([REFRESH, ME])('%s의 서버 오류는 에러로 알리고 다음에 다시 확인한다', async (url) => {
    const normal = { [REFRESH]: () => ok({ access: 'new' }), [ME]: () => ok(USER) }

    routes = { ...normal, [url]: () => fail(500, 'INTERNAL_ERROR') }

    await expect(auth.restore()).rejects.toMatchObject({ status: 500 })
    expect(auth.isReady).toBe(false)
    expect(auth.isLoggedIn).toBe(false)

    routes = normal
    await auth.restore()

    expect(auth.isLoggedIn).toBe(true)
  })
})

describe('만료와 승인 상태', () => {
  it('여러 요청이 함께 만료돼도 만료 안내를 남긴다', () => {
    auth.setAccessToken('old')
    auth.setUser(USER)
    auth.expire()
    auth.expire()

    expect(auth.isExpired).toBe(true)
    expect(auth.isLoggedIn).toBe(false)
  })

  it('승인 상태를 바꾸고 거절 사유를 돌려준다', async () => {
    routes = { '/auth/status/': () => ok({ status: 'rejected', rejected_reason: '반이 달라요' }) }
    auth.setAccessToken('a')
    auth.setUser({ ...USER, status: 'pending' })

    expect(await auth.refreshStatus()).toBe('반이 달라요')
    expect(auth.user).toEqual({ ...USER, status: 'rejected' })
  })

  it('승인되면 내 정보를 다시 받아 위키 id를 채운다', async () => {
    routes = {
      '/auth/status/': () => ok({ status: 'approved', rejected_reason: '' }),
      [ME]: () => ok({ ...USER, wiki_document_id: 7 }),
    }
    auth.setAccessToken('a')
    auth.setUser({ ...USER, status: 'pending', wikiDocumentId: null })

    await auth.refreshStatus()

    expect(auth.user).toEqual({ ...USER, wikiDocumentId: 7 })
  })

  it('확인하는 동안 로그아웃하면 사용자를 되살리지 않는다', async () => {
    routes = {
      '/auth/status/': () => {
        auth.clear()

        return ok({ status: 'approved', rejected_reason: '' })
      },
    }

    auth.setAccessToken('a')
    auth.setUser({ ...USER, status: 'pending' })
    await auth.refreshStatus()

    expect(auth.user).toBeNull()
  })

  it('확인하는 동안 다른 계정으로 바꾸면 이전 계정의 상태를 반영하지 않는다', async () => {
    const other = { ...USER, id: USER.id + 1, status: 'pending' }
    routes = {
      '/auth/status/': () => {
        auth.setAccessToken('b')
        auth.setUser(other)

        return ok({ status: 'approved', rejected_reason: '' })
      },
    }

    auth.setAccessToken('a')
    auth.setUser({ ...USER, status: 'pending' })
    await auth.refreshStatus()

    expect(auth.user).toEqual(other)
  })

  it('내 정보를 받는 동안 다른 계정으로 바꾸면 이전 계정의 정보를 넣지 않는다', async () => {
    const other = { ...USER, id: USER.id + 1 }
    routes = {
      '/auth/status/': () => ok({ status: 'approved', rejected_reason: '' }),
      [ME]: () => {
        auth.setAccessToken('b')
        auth.setUser(other)

        return ok({ ...USER, wiki_document_id: 7 })
      },
    }

    auth.setAccessToken('a')
    auth.setUser({ ...USER, status: 'pending' })
    await auth.refreshStatus()

    expect(auth.user).toEqual(other)
  })
})

describe('역할', () => {
  it.each([
    ['root', 'approved', true, true],
    ['leader', 'approved', false, true],
    ['member', 'approved', false, false],
    ['root', 'pending', false, false],
    ['leader', 'rejected', false, false],
  ])('%s (%s): 루트 %s, 관리자 %s', (role, status, isRoot, isAdmin) => {
    auth.setAccessToken('a')
    auth.setUser({ ...USER, role, status })

    expect(auth.isRoot).toBe(isRoot)
    expect(auth.isAdmin).toBe(isAdmin)
  })
})

describe('탭 동기화', () => {
  const login = { [LOGIN]: () => ok({ access: 'a', user: USER }) }

  it('로그인하면 토큰 없이 사용자 id만 알린다', async () => {
    routes = login
    await auth.login({ email: 'a@b.c', password: 'pw' })

    expect(vi.mocked(announceLogin).mock.calls).toEqual([[USER.id]])
  })

  it('로그아웃에 성공했을 때만 알린다', async () => {
    auth.setAccessToken('a')
    auth.setUser(USER)
    routes = { [LOGOUT]: () => fail(500, 'INTERNAL_ERROR') }
    await auth.logout().catch(() => {})

    expect(announceLogout).not.toHaveBeenCalled()

    routes = { [LOGOUT]: () => ok(null) }
    await auth.logout()

    expect(announceLogout).toHaveBeenCalledOnce()
  })

  it('다른 탭의 로그아웃은 다시 알리지 않고 만료 안내도 지운다', () => {
    auth.setAccessToken('a')
    auth.isExpired = true
    auth.leave()

    expect(auth.accessToken).toBeNull()
    expect(auth.isExpired).toBe(false)
    expect(announceLogout).not.toHaveBeenCalled()
  })

  it.each([
    ['같은 사용자', 'a', USER, false],
    ['다른 사용자', 'a', { ...USER, id: 2 }, true],
    ['사용자를 확인하는 중', 'a', null, true],
    ['비로그인', null, null, false],
  ])('다른 탭에서 로그인: 이 탭이 %s', (name, token, user, expected) => {
    auth.setAccessToken(token)
    auth.setUser(user)

    expect(auth.isReplacedBy(USER.id)).toBe(expected)
  })

  it('복구하는 동안 다른 탭에서 로그아웃하면 사용자를 되살리지 않는다', async () => {
    routes = {
      [REFRESH]: () => ok({ access: 'new' }),
      [ME]: () => {
        auth.leave()

        return ok(USER)
      },
    }

    await auth.restore()

    expect(auth.user).toBeNull()
    expect(auth.isReady).toBe(true)
  })
})
