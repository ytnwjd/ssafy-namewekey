import { describe, expect, it } from 'vitest'

import { formatRemaining } from '@/utils/duration'
import { toLoginFailure, validateLogin } from '@/utils/loginError'
import { toSafePath } from '@/utils/redirect'

describe('돌아갈 주소', () => {
  it.each(['/', '/wiki', '/wiki/3?tab=a&x=1#top', '/posts?next=//a.com'])('%s', (path) => {
    expect(toSafePath(path)).toBe(path)
  })

  it.each([
    'https://evil.com',
    '//evil.com',
    '//evil.com/wiki',
    '/\\evil.com',
    '\\\\evil.com',
    '/\t/evil.com',
    '/\n/evil.com',
    '/.//evil.com',
    '/a/..//evil.com',
    ' //evil.com',
    'javascript:alert(1)',
    'wiki',
    '',
    undefined,
    null,
    ['/wiki', '/jobs'],
  ])('%j은 홈으로 바꾼다', (path) => {
    expect(toSafePath(path)).toBe('/')
  })
})

describe('남은 시간', () => {
  it.each([
    [600, '10분'],
    [599, '9분 59초'],
    [60, '1분'],
    [59.2, '1분'],
    [5, '5초'],
    [0, '0초'],
    [-3, '0초'],
  ])('%s초 → %s', (seconds, expected) => {
    expect(formatRemaining(seconds)).toBe(expected)
  })
})

describe('로그인 입력', () => {
  it.each([
    ['', '이메일을 입력해 주세요.'],
    ['  ', '이메일을 입력해 주세요.'],
    ['ssafy', '이메일 형식을 확인해 주세요.'],
    ['ssafy@a', '이메일 형식을 확인해 주세요.'],
  ])('이메일 %j', (email, expected) => {
    expect(validateLogin({ email, password: 'pw' })).toEqual({ email: expected })
  })

  it('비밀번호가 비면 알린다', () => {
    expect(validateLogin({ email: ' a@b.com ', password: '' })).toEqual({
      password: '비밀번호를 입력해 주세요.',
    })
  })

  it('비밀번호의 공백은 그대로 인정한다', () => {
    expect(validateLogin({ email: 'a@b.com', password: ' ' })).toEqual({})
  })
})

describe('로그인 실패', () => {
  it('불일치는 제한 안내를 덧붙인다', () => {
    const failure = toLoginFailure({ code: 'LOGIN_FAILED', message: '올바르지 않아요.' })

    expect(failure).toEqual({
      message: '올바르지 않아요. (5회 실패 시 10분간 제한)',
      retryAfter: 0,
    })
  })

  it('제한되면 남은 시간을 돌려준다', () => {
    const error = { code: 'TOO_MANY_REQUESTS', message: '', details: { retryAfter: 598 } }

    expect(toLoginFailure(error).retryAfter).toBe(598)
  })

  it.each([{}, undefined, { retryAfter: 'x' }])('남은 시간이 없으면 서버 문구: %j', (details) => {
    const error = { code: 'TOO_MANY_REQUESTS', message: '잠시 후 다시', details }

    expect(toLoginFailure(error)).toEqual({ message: '잠시 후 다시', retryAfter: 0 })
  })

  it('그 밖의 오류는 서버 문구를 쓴다', () => {
    const error = { code: 'NETWORK_ERROR', message: '연결할 수 없어요.', details: {} }

    expect(toLoginFailure(error).message).toBe('연결할 수 없어요.')
  })
})
