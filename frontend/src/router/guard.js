import { toSafePath } from '@/utils/redirect'

/**
 * 라우트의 meta.access. 없으면 승인된 사용자만 볼 수 있다.
 * public: 누구나, guest: 로그인 전, unapproved: 로그인했지만 승인 전, admin: 반장 · 루트,
 * root: 루트 관리자만
 */
export const ACCESS = {
  PUBLIC: 'public',
  GUEST: 'guest',
  UNAPPROVED: 'unapproved',
  ADMIN: 'admin',
  ROOT: 'root',
}

/** 로그인해야 볼 수 있는 화면인지. */
export function needsLogin(access) {
  return access !== ACCESS.PUBLIC && access !== ACCESS.GUEST
}

/** 로그인 화면 위치. 홈이 아니면 로그인한 뒤 돌아올 주소를 붙인다. */
export function toLogin(fullPath) {
  return fullPath === '/' ? { name: 'login' } : { name: 'login', query: { redirect: fullPath } }
}

/** 로그인 상태에 따라 이 화면을 보여줄지(true), 어디로 보낼지 정한다. */
export function resolveAccess(to, auth) {
  const { access } = to.meta

  if (access === ACCESS.PUBLIC) {
    return true
  }

  if (!auth.isLoggedIn) {
    return access === ACCESS.GUEST ? true : toLogin(to.fullPath)
  }

  if (!auth.isApproved) {
    return access === ACCESS.UNAPPROVED ? true : { name: 'pending' }
  }

  if (access === ACCESS.GUEST) {
    return toSafePath(to.query.redirect)
  }

  if (access === ACCESS.ADMIN) {
    return auth.isAdmin ? true : { name: 'main' }
  }

  if (access === ACCESS.ROOT) {
    return auth.isRoot ? true : { name: 'main' }
  }

  return access === ACCESS.UNAPPROVED ? { name: 'main' } : true
}

/** 로그인 상태를 확인한 뒤 화면 이동을 허용한다. */
export function createAuthGuard(getAuth) {
  return async (to) => {
    const auth = getAuth()

    try {
      await auth.restore()
    } catch (error) {
      // 로그인 화면은 서버 상태를 몰라도 보여준다. 그 밖에는 에러 화면으로 간다.
      if (needsLogin(to.meta.access)) {
        throw error
      }
    }

    return resolveAccess(to, auth)
  }
}
