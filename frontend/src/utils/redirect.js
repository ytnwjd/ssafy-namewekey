const HOME = '/'
const BASE = 'http://wekey.invalid'

/** 로그인 후 돌아갈 주소. 우리 서비스 안의 경로가 아니면 홈으로 보낸다. */
export function toSafePath(value) {
  if (typeof value !== 'string' || !value.startsWith('/')) {
    return HOME
  }

  try {
    const url = new URL(value, BASE)

    // '//evil.com', '/\evil.com', '/./\/evil.com'처럼 다른 주소로 읽히는 값
    if (url.origin !== BASE || url.pathname.startsWith('//')) {
      return HOME
    }

    return url.pathname + url.search + url.hash
  } catch {
    return HOME
  }
}
