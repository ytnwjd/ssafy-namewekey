import { emailError } from '@/utils/loginError'

export const MAX_DESIRED_ROLES = 3
export const MAX_SKILLS = 30

/** 보유 기술 숙련도. 서버의 UserSkill.Level과 같다. */
export const SKILL_LEVELS = [
  { value: 0, label: '경험 없음' },
  { value: 1, label: '미숙' },
  { value: 2, label: '숙련' },
]

/** 비밀번호 규칙 안내 문구. 흔한 비밀번호 · 이메일과 비슷한지는 서버가 검사한다. */
export function passwordError(password) {
  if (!password) {
    return '비밀번호를 입력해 주세요.'
  }

  if (password.length < 8) {
    return '비밀번호는 8자 이상이어야 해요.'
  }

  if (!/[A-Za-z]/.test(password) || !/[0-9]/.test(password)) {
    return '비밀번호는 영문과 숫자를 모두 포함해야 해요.'
  }

  return ''
}

/** 가입 입력을 확인해 칸별 안내 문구를 돌려준다. 문제가 없으면 빈 객체. */
export function validateSignup(form, { checkedEmail }) {
  const errors = {
    name: form.name.trim() ? '' : '이름을 입력해 주세요.',
    email: emailError(form.email),
    password: passwordError(form.password),
    passwordConfirm: form.passwordConfirm === form.password ? '' : '비밀번호가 일치하지 않아요.',
    classId: form.classId === null ? '반을 선택해 주세요.' : '',
    desiredRoles: form.desiredRoles.length ? '' : '희망 직군을 1개 이상 골라 주세요.',
    termsAgreed: form.termsAgreed ? '' : '이용약관과 개인정보 수집에 동의해 주세요.',
  }

  if (!errors.email && checkedEmail !== normalizeEmail(form.email)) {
    errors.email = '이메일 중복 확인을 해 주세요.'
  }

  if (!errors.passwordConfirm && !form.passwordConfirm) {
    errors.passwordConfirm = '비밀번호를 한 번 더 입력해 주세요.'
  }

  return Object.fromEntries(Object.entries(errors).filter(([, message]) => message))
}

/** 서버와 같은 기준으로 이메일을 비교한다. */
export function normalizeEmail(email) {
  return email.trim().toLowerCase()
}

/** 직군을 고르거나 뺀다. 고른 순서가 희망 순위이고, 가득 차면 그대로 둔다. */
export function toggleRole(roles, slug) {
  if (roles.includes(slug)) {
    return roles.filter((role) => role !== slug)
  }

  return roles.length < MAX_DESIRED_ROLES ? [...roles, slug] : roles
}

/** 서버에 보낼 가입 요청. */
export function toSignupRequest(form) {
  return {
    email: normalizeEmail(form.email),
    password: form.password,
    name: form.name.trim(),
    classId: form.classId,
    skills: form.skills.map(({ slug, level }) => ({ skillSlug: slug, level })),
    desiredRoles: form.desiredRoles,
    termsAgreed: form.termsAgreed,
    isDemoConsented: form.isDemoConsented,
  }
}

export function firstMessage(value) {
  if (typeof value === 'string') {
    return value
  }

  if (Array.isArray(value)) {
    return value.map(firstMessage).find(Boolean) ?? ''
  }

  if (value && typeof value === 'object') {
    return firstMessage(Object.values(value))
  }

  return ''
}

const FIELDS = ['name', 'email', 'password', 'classId', 'desiredRoles', 'skills', 'termsAgreed']

/** 가입 실패를 칸별 문구와 칸에 붙일 수 없는 문구로 나눈다. */
export function toSignupFailure(error) {
  const fields = {}

  for (const field of FIELDS) {
    const message = firstMessage(error.details?.[field])

    if (message) {
      fields[field] = message
    }
  }

  const hasFields = Object.keys(fields).length > 0

  return { fields, message: hasFields ? '' : error.message }
}
