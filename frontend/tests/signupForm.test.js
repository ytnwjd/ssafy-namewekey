import { beforeEach, describe, expect, it, vi } from 'vitest'

import { checkEmail, signup } from '@/api/auth'
import client from '@/api/client'
import { fetchJobRoles, searchSkills } from '@/api/profiles'
import {
  passwordError,
  toggleRole,
  toSignupFailure,
  toSignupRequest,
  validateSignup,
} from '@/utils/signupForm'

const filled = (overrides = {}) => ({
  name: '김싸피',
  email: 'Ssafy@Example.com ',
  password: 'wekey2026',
  passwordConfirm: 'wekey2026',
  classId: 3,
  desiredRoles: ['ai'],
  skills: [],
  termsAgreed: true,
  isDemoConsented: false,
  ...overrides,
})

const checked = { checkedEmail: 'ssafy@example.com' }

describe('비밀번호 규칙', () => {
  it.each([
    ['', '비밀번호를 입력해 주세요.'],
    ['abc1234', '비밀번호는 8자 이상이어야 해요.'],
    ['abcdefgh', '비밀번호는 영문과 숫자를 모두 포함해야 해요.'],
    ['12345678', '비밀번호는 영문과 숫자를 모두 포함해야 해요.'],
    ['비밀번호12345', '비밀번호는 영문과 숫자를 모두 포함해야 해요.'],
    ['abcd1234', ''],
    ['A 1 b 2 c', ''],
  ])('%j', (password, expected) => {
    expect(passwordError(password)).toBe(expected)
  })
})

describe('가입 입력', () => {
  it('모두 맞으면 오류가 없다', () => {
    expect(validateSignup(filled(), checked)).toEqual({})
  })

  it('비어 있는 칸을 모두 알린다', () => {
    const form = filled({
      name: '  ',
      email: '',
      password: '',
      passwordConfirm: '',
      classId: null,
      desiredRoles: [],
      termsAgreed: false,
    })

    expect(validateSignup(form, { checkedEmail: '' })).toEqual({
      name: '이름을 입력해 주세요.',
      email: '이메일을 입력해 주세요.',
      password: '비밀번호를 입력해 주세요.',
      passwordConfirm: '비밀번호를 한 번 더 입력해 주세요.',
      classId: '반을 선택해 주세요.',
      desiredRoles: '희망 직군을 1개 이상 골라 주세요.',
      termsAgreed: '이용약관과 개인정보 수집에 동의해 주세요.',
    })
  })

  it('중복 확인한 이메일과 다르면 다시 확인하게 한다', () => {
    const errors = validateSignup(filled({ email: 'other@example.com' }), checked)

    expect(errors).toEqual({ email: '이메일 중복 확인을 해 주세요.' })
  })

  it('형식이 틀린 이메일은 형식부터 알린다', () => {
    expect(validateSignup(filled({ email: 'ssafy' }), checked).email).toBe(
      '이메일 형식을 확인해 주세요.',
    )
  })

  it('비밀번호 확인이 다르면 알린다', () => {
    const errors = validateSignup(filled({ passwordConfirm: 'wekey2025' }), checked)

    expect(errors).toEqual({ passwordConfirm: '비밀번호가 일치하지 않아요.' })
  })

  it('반 id 0도 선택한 것으로 본다', () => {
    expect(validateSignup(filled({ classId: 0 }), checked)).toEqual({})
  })
})

describe('희망 직군', () => {
  it('고른 순서대로 쌓는다', () => {
    expect(toggleRole(toggleRole([], 'ai'), 'backend')).toEqual(['ai', 'backend'])
  })

  it('다시 고르면 빼고 뒤의 순위가 당겨진다', () => {
    expect(toggleRole(['ai', 'backend', 'data'], 'ai')).toEqual(['backend', 'data'])
  })

  it('3개가 차면 더 고르지 않는다', () => {
    const roles = ['ai', 'backend', 'data']

    expect(toggleRole(roles, 'mobile')).toBe(roles)
  })
})

describe('가입 요청', () => {
  it('이메일 · 이름을 정리하고 스킬은 slug와 숙련도만 보낸다', () => {
    const skills = [{ slug: 'python', name: 'Python', level: 2 }]

    expect(toSignupRequest(filled({ name: ' 김싸피 ', skills }))).toEqual({
      email: 'ssafy@example.com',
      password: 'wekey2026',
      name: '김싸피',
      classId: 3,
      skills: [{ skillSlug: 'python', level: 2 }],
      desiredRoles: ['ai'],
      termsAgreed: true,
      isDemoConsented: false,
    })
  })

  it('비밀번호 앞뒤 공백은 지우지 않는다', () => {
    expect(toSignupRequest(filled({ password: ' wekey2026 ' })).password).toBe(' wekey2026 ')
  })
})

describe('가입 실패', () => {
  it('칸별 첫 문구를 꺼낸다', () => {
    const error = {
      message: '입력값을 확인해 주세요.',
      details: {
        password: ['너무 흔한 비밀번호예요.', '8자 이상'],
        classId: ['없는 반이에요.'],
        skills: [{}, { level: ['올바른 선택이 아니에요.'] }],
        unknown: ['무시'],
      },
    }

    expect(toSignupFailure(error)).toEqual({
      fields: {
        password: '너무 흔한 비밀번호예요.',
        classId: '없는 반이에요.',
        skills: '올바른 선택이 아니에요.',
      },
      message: '',
    })
  })

  it('이메일 중복은 이메일 칸에 보여준다', () => {
    const error = {
      code: 'EMAIL_DUPLICATED',
      message: '이미 사용 중인 이메일이에요.',
      details: { email: ['이미 사용 중인 이메일이에요.'] },
    }

    expect(toSignupFailure(error).fields).toEqual({ email: '이미 사용 중인 이메일이에요.' })
  })

  it('칸에 붙일 수 없으면 전체 문구를 보여준다', () => {
    const error = { code: 'NETWORK_ERROR', message: '서버에 연결할 수 없어요.', details: {} }

    expect(toSignupFailure(error)).toEqual({ fields: {}, message: '서버에 연결할 수 없어요.' })
  })
})

describe('가입 API', () => {
  let get
  let post

  beforeEach(() => {
    vi.restoreAllMocks()
    get = vi.spyOn(client, 'get')
    post = vi.spyOn(client, 'post').mockResolvedValue({})
  })

  it('로그인 없이 이메일 중복을 확인한다', async () => {
    await checkEmail('a@b.com')

    expect(post).toHaveBeenCalledWith(
      '/auth/email-check/',
      { email: 'a@b.com' },
      {
        skipAuth: true,
      },
    )
  })

  it('로그인 없이 가입을 신청한다', async () => {
    await signup({ email: 'a@b.com' })

    expect(post.mock.lastCall[0]).toBe('/auth/signup/')
    expect(post.mock.lastCall[2]).toMatchObject({ skipAuth: true })
  })

  it.each([
    [[{ slug: 'ai' }], [{ slug: 'ai' }]],
    [{ results: [{ slug: 'ai' }], count: 1 }, [{ slug: 'ai' }]],
    [null, []],
  ])('직군 응답 %j', async (response, expected) => {
    get.mockResolvedValue(response)

    expect(await fetchJobRoles()).toEqual(expected)
    expect(get).toHaveBeenCalledWith('/job-roles/', { skipAuth: true })
  })

  it('검색어로 스킬을 찾는다', async () => {
    const { signal } = new AbortController()

    get.mockResolvedValue([{ slug: 'python' }])

    expect(await searchSkills('py', { signal })).toEqual([{ slug: 'python' }])
    expect(get).toHaveBeenCalledWith('/skills/', { params: { q: 'py' }, skipAuth: true, signal })
  })
})
