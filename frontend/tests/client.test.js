import axios, { AxiosError } from 'axios'
import { createPinia, setActivePinia } from 'pinia'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import client, { ApiError, refreshAccessToken, setAuthHandlers } from '@/api/client'
import { useAuthStore } from '@/stores/auth'

const REFRESH = '/api/v1/auth/token/refresh/'
const ok = (data) => ({ status: 200, data: { code: 'SUCCESS', message: null, data } })
const fail = (status, code, details) => ({
  status,
  data: { code, message: `${code} 문구`, data: null, details },
})
const unauthorized = () => fail(401, 'TOKEN_INVALID')
const tokenOf = (config) => config.headers.get('Authorization')?.replace('Bearer ', '') ?? null

let auth
let onSessionExpired
let calls
let handle

/** 서버 대신 handle(config)의 결과를 돌려주는 가짜 adapter. */
async function fakeAdapter(config) {
  calls.push(config)
  const { status, data } = await handle(config)
  const response = { status, data, config, headers: {} }

  if (status < 400) {
    return response
  }

  throw new AxiosError('실패', undefined, config, null, response)
}

const isRefresh = (config) => config.url === REFRESH
const refreshCount = () => calls.filter(isRefresh).length

/** access가 'new'일 때만 성공하고, 재발급은 refresh()의 결과를 주는 서버. */
function expiredServer(refresh = () => ok({ access: 'new' })) {
  handle = (config) => {
    if (isRefresh(config)) {
      return refresh()
    }

    return tokenOf(config) === 'new' ? ok({ done: true }) : unauthorized()
  }
}

beforeEach(() => {
  vi.stubGlobal('navigator', {})
  setActivePinia(createPinia())
  auth = useAuthStore()
  onSessionExpired = vi.fn(() => auth.clear())

  setAuthHandlers({
    getAccessToken: () => auth.accessToken,
    onTokenRefreshed: auth.setAccessToken,
    onSessionExpired,
  })

  calls = []
  axios.defaults.adapter = fakeAdapter
  client.defaults.adapter = fakeAdapter
})

afterEach(() => vi.unstubAllGlobals())

describe('요청', () => {
  beforeEach(() => {
    handle = () => ok(null)
  })

  it('본문과 쿼리의 키를 snake_case로 바꾸고 값은 그대로 둔다', async () => {
    const body = { classId: 1, items: [{ skillSlug: 'fooBar' }] }

    await client.post('/jobs/', body, { params: { jobRole: 'backEnd' } })

    expect(JSON.parse(calls[0].data)).toEqual({ class_id: 1, items: [{ skill_slug: 'fooBar' }] })
    expect(calls[0].params).toEqual({ job_role: 'backEnd' })
    expect(body).toEqual({ classId: 1, items: [{ skillSlug: 'fooBar' }] })
  })

  it('FormData는 바꾸지 않는다', async () => {
    const form = new FormData()

    form.append('post_id', '1')
    await client.post('/files/', form)

    expect(calls[0].data).toBe(form)
  })

  it('access를 붙이고 쿠키를 함께 보낸다', async () => {
    auth.setAccessToken('a')
    await client.get('/jobs/')

    expect(tokenOf(calls[0])).toBe('a')
    expect(calls[0].withCredentials).toBe(true)
  })

  it('skipAuth 요청에는 access를 붙이지 않는다', async () => {
    auth.setAccessToken('a')
    await client.post('/auth/login/', {}, { skipAuth: true })

    expect(tokenOf(calls[0])).toBe(null)
  })

  it('절대 주소를 줘도 다른 서버로 보내지 않는다', async () => {
    auth.setAccessToken('a')
    await client.get('https://evil.test/x')

    expect(client.getUri(calls[0])).toMatch(/^\/api\/v1\//)
  })
})

describe('응답', () => {
  it('data만 꺼내 camelCase로 바꾸고 slug 키와 값은 그대로 둔다', async () => {
    handle = () =>
      ok({ created_at: 'a_b', scores: { 'machine-learning': 1 }, results: [{ is_on: 1 }] })

    expect(await client.get('/x/')).toEqual({
      createdAt: 'a_b',
      scores: { 'machine-learning': 1 },
      results: [{ isOn: 1 }],
    })
  })

  it('data가 null이면 null을 돌려준다', async () => {
    handle = () => ok(null)

    expect(await client.delete('/x/')).toBe(null)
  })

  it('파일은 그대로 돌려준다', async () => {
    const file = new Blob(['x'])

    handle = () => ({ status: 200, data: file })

    expect(await client.get('/files/1/')).toBe(file)
  })
})

describe('에러', () => {
  it('code · message · details · status로 통일한다', async () => {
    handle = () => fail(400, 'VALIDATION_ERROR', { class_id: ['필수예요.'] })
    const error = await client.get('/x/').catch((e) => e)

    expect(error).toBeInstanceOf(ApiError)

    expect(error).toMatchObject({
      code: 'VALIDATION_ERROR',
      message: 'VALIDATION_ERROR 문구',
      details: { classId: ['필수예요.'] },
      status: 400,
    })
  })

  it('Blob으로 온 에러도 읽는다', async () => {
    handle = () => ({ status: 404, data: new Blob([JSON.stringify(fail(404, 'NOT_FOUND').data)]) })

    await expect(client.get('/files/1/')).rejects.toMatchObject({ code: 'NOT_FOUND', status: 404 })
  })

  it('공통 형식이 아니면 UNKNOWN_ERROR', async () => {
    handle = () => ({ status: 502, data: '<html>' })

    await expect(client.get('/x/')).rejects.toMatchObject({ code: 'UNKNOWN_ERROR', status: 502 })
  })

  it('응답이 없으면 NETWORK_ERROR', async () => {
    handle = () => {
      throw new AxiosError('Network Error')
    }

    await expect(client.get('/x/')).rejects.toMatchObject({ code: 'NETWORK_ERROR', status: null })
  })

  it('취소하면 REQUEST_CANCELED', async () => {
    const signal = AbortSignal.abort()

    await expect(client.get('/x/', { signal })).rejects.toMatchObject({ code: 'REQUEST_CANCELED' })
  })
})

describe('토큰 자동 갱신', () => {
  beforeEach(() => auth.setAccessToken('old'))

  it('401이면 재발급하고 원래 요청을 같은 본문으로 재시도한다', async () => {
    expiredServer()

    expect(await client.post('/x/', { classId: 1 })).toEqual({ done: true })
    expect(auth.accessToken).toBe('new')
    expect(calls).toHaveLength(3)
    expect(calls[1]).toMatchObject({ url: REFRESH, withCredentials: true, method: 'post' })
    expect(calls[2].data).toBe(calls[0].data)
    expect(client.getUri(calls[2])).toBe('/api/v1/x/')
  })

  it('동시에 실패해도 재발급은 한 번만 한다', async () => {
    expiredServer()
    await Promise.all([client.get('/a/'), client.get('/b/'), client.get('/c/')])

    expect(refreshCount()).toBe(1)
  })

  it('늦게 도착한 401은 이미 받은 새 토큰으로 재시도만 한다', async () => {
    let release
    const gate = new Promise((resolve) => (release = resolve))

    expiredServer()
    const server = handle

    handle = async (config) => {
      if (config.url === '/slow/' && tokenOf(config) === 'old') {
        await gate
      }

      return server(config)
    }

    const slow = client.get('/slow/')

    await client.get('/fast/')
    release()

    expect(await slow).toEqual({ done: true })
    expect(refreshCount()).toBe(1)
  })

  it('다음 만료 때는 다시 재발급한다', async () => {
    expiredServer()
    await client.get('/a/')
    auth.setAccessToken('old')
    await client.get('/b/')

    expect(refreshCount()).toBe(2)
  })

  it('refresh도 만료되면 세션을 끝내고 에러를 던진다', async () => {
    expiredServer(unauthorized)

    await expect(client.get('/x/')).rejects.toMatchObject({ code: 'TOKEN_INVALID', status: 401 })
    expect(onSessionExpired).toHaveBeenCalledOnce()
    expect(auth.isLoggedIn).toBe(false)
  })

  it('재발급이 서버 오류로 실패하면 로그아웃시키지 않는다', async () => {
    expiredServer(() => fail(500, 'INTERNAL_ERROR'))

    await expect(client.get('/x/')).rejects.toMatchObject({ code: 'INTERNAL_ERROR' })
    expect(onSessionExpired).not.toHaveBeenCalled()
    expect(auth.accessToken).toBe('old')
  })

  it('재시도도 401이면 멈춘다', async () => {
    handle = (config) => (isRefresh(config) ? ok({ access: 'new' }) : unauthorized())

    await expect(client.get('/x/')).rejects.toMatchObject({ status: 401 })
    expect(calls).toHaveLength(3)
  })

  it('403과 skipAuth의 401은 재발급하지 않는다', async () => {
    handle = () => fail(403, 'ACCOUNT_NOT_APPROVED')

    await expect(client.get('/x/')).rejects.toMatchObject({ code: 'ACCOUNT_NOT_APPROVED' })

    handle = unauthorized

    await expect(client.post('/auth/login/', {}, { skipAuth: true })).rejects.toBeInstanceOf(
      ApiError,
    )

    expect(refreshCount()).toBe(0)
  })

  it.each([null, 'old'])('skipAuth의 401은 재시도하지 않는다 (access: %s)', async (token) => {
    auth.setAccessToken(token)
    handle = unauthorized
    await client.post('/auth/login/', {}, { skipAuth: true }).catch(() => {})

    expect(calls).toHaveLength(1)
  })

  it('재발급 중에 로그아웃하면 다시 로그인시키지 않는다', async () => {
    expiredServer(() => {
      auth.clear()

      return ok({ access: 'new' })
    })

    await expect(client.get('/x/')).rejects.toMatchObject({ code: 'REQUEST_CANCELED' })
    expect(auth.isLoggedIn).toBe(false)
  })

  it('재발급 중에 다시 로그인하면 그 토큰을 유지한다', async () => {
    handle = () => {
      auth.setAccessToken('login')

      return ok({ access: 'new' })
    }

    expect(await refreshAccessToken()).toBe('login')
    expect(auth.accessToken).toBe('login')
  })

  it('브라우저 잠금이 있으면 탭 사이에서도 한 번에 하나만 재발급한다', async () => {
    const request = vi.fn((name, run) => run())

    vi.stubGlobal('navigator', { locks: { request } })
    expiredServer()
    await client.get('/x/')

    expect(request).toHaveBeenCalledWith('wekey-token-refresh', expect.any(Function))
  })
})

describe('로그인 복구', () => {
  it('refresh 쿠키가 살아 있으면 access를 되찾는다', async () => {
    handle = () => ok({ access: 'new' })

    expect(await auth.restore()).toBe(true)
    expect(auth.accessToken).toBe('new')
  })

  it.each([unauthorized, () => ({ status: 200, data: '<html>' })])(
    '실패하면 비로그인으로 시작하고 만료 처리는 하지 않는다',
    async (result) => {
      handle = result

      expect(await auth.restore()).toBe(false)
      expect(auth.isLoggedIn).toBe(false)
      expect(onSessionExpired).not.toHaveBeenCalled()
    },
  )
})
