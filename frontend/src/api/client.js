import axios from 'axios'
import humps from 'humps'

const BASE_URL = '/api/v1'
const REFRESH_URL = '/auth/token/refresh/'
const REFRESH_TIMEOUT_MS = 10_000
const REFRESH_LOCK = 'wekey-token-refresh'

/** API 실패를 하나의 모양으로 통일한 에러. 화면은 code로 분기하고 message를 보여준다. */
export class ApiError extends Error {
  constructor({ code, message, details = {}, status = null }, options) {
    super(message, options)

    this.name = 'ApiError'
    this.code = code
    this.details = details
    this.status = status
  }
}

let auth = {
  getAccessToken: () => null,
  onTokenRefreshed: () => {},
  onSessionExpired: () => {},
}

/** 로그인 상태(store)와 연결한다. store가 client를 쓰므로 순환 import를 피하려고 주입받는다. */
export function setAuthHandlers(handlers) {
  auth = { ...auth, ...handlers }
}

// 스킬 slug('machine-learning')처럼 값이 키로 쓰인 경우는 바꾸지 않는다.
const convertSnakeKey = (key, convert) => (/^[a-z][a-z0-9_]*$/.test(key) ? convert(key) : key)
const convertCamelKey = (key, convert) => (/^[a-z][a-zA-Z0-9]*$/.test(key) ? convert(key) : key)

function isPlain(value) {
  if (Array.isArray(value)) {
    return true
  }

  if (value === null || typeof value !== 'object') {
    return false
  }

  const prototype = Object.getPrototypeOf(value)

  return prototype === Object.prototype || prototype === null
}

/** 서버 응답(snake_case)을 화면 모양(camelCase)으로. WebSocket 메시지에도 쓴다. */
export const toCamel = (value) =>
  isPlain(value) ? humps.camelizeKeys(value, convertSnakeKey) : value

// FormData · Blob · 문자열은 건드리지 않는다.
const toSnake = (value) => (isPlain(value) ? humps.decamelizeKeys(value, convertCamelKey) : value)

const isEnvelope = (body) => isPlain(body) && typeof body.code === 'string' && 'data' in body

async function readBody(data) {
  if (!(data instanceof Blob)) {
    return data
  }

  // 파일 다운로드가 실패하면 에러 JSON도 Blob으로 온다.
  try {
    return JSON.parse(await data.text())
  } catch {
    return null
  }
}

async function toApiError(error) {
  if (error instanceof ApiError) {
    return error
  }

  if (axios.isCancel(error)) {
    return new ApiError({ code: 'REQUEST_CANCELED', message: '요청을 취소했어요.' })
  }

  if (!error.response) {
    return new ApiError(
      {
        code: 'NETWORK_ERROR',
        message: '서버에 연결할 수 없어요. 잠시 후 다시 시도해 주세요.',
      },
      { cause: error },
    )
  }

  const { status, data } = error.response
  const body = await readBody(data)

  if (isEnvelope(body)) {
    return new ApiError(
      {
        code: body.code,
        message: body.message,
        details: toCamel(body.details ?? {}),
        status,
      },
      { cause: error },
    )
  }

  return new ApiError(
    {
      code: 'UNKNOWN_ERROR',
      message: '문제가 생겼어요. 잠시 후 다시 시도해 주세요.',
      status,
    },
    { cause: error },
  )
}

async function requestNewToken() {
  const tokenBefore = auth.getAccessToken()
  let token

  try {
    const response = await axios.post(BASE_URL + REFRESH_URL, null, {
      withCredentials: true,
      timeout: REFRESH_TIMEOUT_MS,
    })

    token = response.data?.data?.access
  } catch (error) {
    throw await toApiError(error)
  }

  if (!token) {
    throw new ApiError({ code: 'UNKNOWN_ERROR', message: '로그인 정보를 확인하지 못했어요.' })
  }

  const current = auth.getAccessToken()

  if (current !== tokenBefore) {
    // 기다리는 동안 로그아웃하거나 다시 로그인했다면 그 상태를 덮어쓰지 않는다.
    if (current) {
      return current
    }

    throw new ApiError({ code: 'REQUEST_CANCELED', message: '로그아웃했어요.' })
  }

  auth.onTokenRefreshed(token)

  return token
}

/** 토큰 쿠키를 바꾸는 요청을 한 번에 하나만 보낸다. 다른 탭의 요청도 기다린다. */
export async function withTokenLock(request) {
  const locks = globalThis.navigator?.locks

  return locks ? locks.request(REFRESH_LOCK, request) : request()
}

let refreshing = null

/**
 * refresh 쿠키로 access를 다시 받는다. 동시에 여러 번 불러도 요청은 한 번만 보낸다.
 * refresh는 쓸 때마다 바뀌므로 여러 탭이 같은 쿠키를 동시에 쓰지 않게 잠근다.
 */
export function refreshAccessToken() {
  if (!refreshing) {
    refreshing = withTokenLock(requestNewToken).finally(() => {
      refreshing = null
    })
  }

  return refreshing
}

const bearer = (token) => `Bearer ${token}`

/** 공통 axios 인스턴스. 성공하면 응답의 data만 camelCase로 돌려주고, 실패하면 ApiError를 던진다. */
const client = axios.create({
  baseURL: BASE_URL,
  withCredentials: true,
  // 다른 주소로 access 토큰이 나가지 않게 항상 baseURL 아래로만 보낸다.
  allowAbsoluteUrls: false,
})

client.interceptors.request.use((config) => {
  config.data = toSnake(config.data)
  config.params = toSnake(config.params)

  const token = config.skipAuth ? null : auth.getAccessToken()

  if (token) {
    config.headers.set('Authorization', bearer(token))
  } else {
    config.headers.delete('Authorization')
  }

  return config
})

/** 401이면 토큰을 다시 받아 원래 요청을 한 번만 재시도한다. */
async function retryWithNewToken(config) {
  const current = auth.getAccessToken()
  const alreadyRefreshed = current && config.headers.get('Authorization') !== bearer(current)

  if (!alreadyRefreshed) {
    try {
      await refreshAccessToken()
    } catch (error) {
      // 서버 오류나 네트워크 문제로 로그아웃시키지 않도록 401일 때만 만료로 본다.
      if (error.status === 401) {
        auth.onSessionExpired()
      }

      throw error
    }
  }

  return client.request({ ...config, isRetry: true })
}

client.interceptors.response.use(
  (response) => (isEnvelope(response.data) ? toCamel(response.data.data) : response.data),
  async (error) => {
    const { config, response } = error

    if (response?.status === 401 && config && !config.skipAuth && !config.isRetry) {
      return retryWithNewToken(config)
    }

    throw await toApiError(error)
  },
)

export default client
