import { describe, expect, it, vi } from 'vitest'

import { ACCESS, createAuthGuard, needsLogin, resolveAccess, toLogin } from '@/router/guard'

const { PUBLIC, GUEST, UNAPPROVED, ADMIN, ROOT } = ACCESS
const LOGIN = { name: 'login', query: { redirect: '/wiki?page=2' } }
const PENDING = { name: 'pending' }
const MAIN = { name: 'main' }
const route = (access, query = {}) => ({ meta: { access }, query, fullPath: '/wiki?page=2' })

const anonymous = { isLoggedIn: false, isApproved: false }
const waiting = { isLoggedIn: true, isApproved: false }
const approved = { isLoggedIn: true, isApproved: true, isAdmin: false }
const admin = { ...approved, isAdmin: true }
const root = { ...admin, isRoot: true }

describe('화면 접근', () => {
  it.each([
    ['비로그인', anonymous, undefined, LOGIN],
    ['비로그인', anonymous, UNAPPROVED, LOGIN],
    ['비로그인', anonymous, GUEST, true],
    ['비로그인', anonymous, PUBLIC, true],
    ['승인 전', waiting, undefined, PENDING],
    ['승인 전', waiting, GUEST, PENDING],
    ['승인 전', waiting, UNAPPROVED, true],
    ['승인 전', waiting, PUBLIC, true],
    ['승인', approved, undefined, true],
    ['승인', approved, GUEST, '/'],
    ['승인', approved, UNAPPROVED, MAIN],
    ['승인', approved, PUBLIC, true],
    ['비로그인', anonymous, ADMIN, LOGIN],
    ['승인 전', waiting, ADMIN, PENDING],
    ['승인', approved, ADMIN, MAIN],
    ['관리자', admin, ADMIN, true],
    ['관리자', admin, undefined, true],
    ['관리자', admin, UNAPPROVED, MAIN],
    ['비로그인', anonymous, ROOT, LOGIN],
    ['승인 전', waiting, ROOT, PENDING],
    ['승인', approved, ROOT, MAIN],
    ['반장', admin, ROOT, MAIN],
    ['루트', root, ROOT, true],
    ['루트', root, ADMIN, true],
  ])('%s 사용자 %o의 %s 화면', (name, auth, access, expected) => {
    expect(resolveAccess(route(access), auth)).toEqual(expected)
  })

  it('로그인한 채 로그인 화면에 오면 돌아갈 주소로 보낸다', () => {
    const to = (redirect) => route(GUEST, { redirect })

    expect(resolveAccess(to('/jobs'), approved)).toBe('/jobs')
    expect(resolveAccess(to('//evil.com'), approved)).toBe('/')
  })

  it.each([
    [undefined, true],
    [UNAPPROVED, true],
    [ADMIN, true],
    [ROOT, true],
    [GUEST, false],
    [PUBLIC, false],
  ])('%s 화면은 로그인이 필요한지: %s', (access, expected) => {
    expect(needsLogin(access)).toBe(expected)
  })

  it('홈에서 왔으면 돌아갈 주소를 붙이지 않는다', () => {
    expect(toLogin('/')).toEqual({ name: 'login' })
  })
})

describe('가드', () => {
  const failing = () => ({ ...anonymous, restore: vi.fn().mockRejectedValue(new Error('500')) })

  it('로그인 상태를 확인한 뒤에 판단한다', async () => {
    const auth = { ...anonymous, restore: async () => Object.assign(auth, approved) }

    expect(await createAuthGuard(() => auth)(route())).toBe(true)
  })

  it.each([undefined, UNAPPROVED, ADMIN])(
    '확인하지 못하면 %s 화면은 에러로 멈춘다',
    async (access) => {
      await expect(createAuthGuard(failing)(route(access))).rejects.toThrow('500')
    },
  )

  it.each([GUEST, PUBLIC])('확인하지 못해도 %s 화면은 보여준다', async (access) => {
    expect(await createAuthGuard(failing)(route(access))).toBe(true)
  })
})
