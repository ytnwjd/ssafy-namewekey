import client, { refreshAccessToken, withTokenLock } from '@/api/client'

const TIMEOUT_MS = 10_000

/** 로그인. access와 user를 돌려주고 refresh는 쿠키로 받는다. */
export function login({ email, password }) {
  // 재발급이 동시에 끝나면 이전 로그인의 쿠키가 새 쿠키를 덮을 수 있다.
  return withTokenLock(() =>
    client.post('/auth/login/', { email, password }, { skipAuth: true, timeout: TIMEOUT_MS }),
  )
}

function requestLogout() {
  // 잠금 안에서 재발급을 기다리면 서로 멈추므로 401 재시도를 하지 않는다.
  return withTokenLock(() =>
    client.post('/auth/logout/', null, { isRetry: true, timeout: TIMEOUT_MS }),
  )
}

/** 로그아웃. 로그인이 이미 만료된 경우도 성공으로 본다. */
export async function logout() {
  try {
    await requestLogout()
  } catch (error) {
    if (error.status !== 401) {
      throw error
    }

    try {
      await refreshAccessToken()
    } catch (refreshError) {
      if (refreshError.status === 401) {
        return
      }

      throw refreshError
    }

    await requestLogout()
  }
}

/** 승인 상태와 거절 사유. */
export function fetchAuthStatus() {
  return client.get('/auth/status/')
}

/** 내 정보. */
export function fetchMe() {
  return client.get('/users/me/', { timeout: TIMEOUT_MS })
}

/** 가입에 쓸 수 있는 이메일인지. 이메일이 주소에 남지 않게 POST로 보낸다. */
export function checkEmail(email) {
  return client.post('/auth/email-check/', { email }, { skipAuth: true })
}

/** 회원가입 신청. 승인 대기로 만들어지고 로그인 토큰은 주지 않는다. */
export function signup(form) {
  return client.post('/auth/signup/', form, { skipAuth: true, timeout: TIMEOUT_MS })
}
