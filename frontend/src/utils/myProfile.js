import { firstMessage, MAX_DESIRED_ROLES } from '@/utils/signupForm'

export const MAX_HEADLINE = 100

const GITHUB_PATTERN = /^https?:\/\/(www\.)?github\.com\/[^\s/][^\s]*$/i

/** 서버 응답을 폼 값으로 바꾼다. 희망 직군은 slug 배열 (순서 = 우선순위). */
export function toProfileForm(profile) {
  return {
    headline: profile.headline ?? '',
    githubUrl: profile.githubUrl ?? '',
    desiredRoles: (profile.desiredRoles ?? []).map((role) => role.slug),
    isDemoConsented: Boolean(profile.isDemoConsented),
  }
}

/**
 * 칸별 오류 문구. 비어 있으면 통과.
 * 희망 직군이 원래 없던 계정(루트 등)은 직군을 안 골라도 다른 칸을 저장할 수 있다.
 */
export function validateProfileForm(form, original) {
  const errors = {}
  const githubUrl = form.githubUrl.trim()

  if (form.headline.trim().length > MAX_HEADLINE) {
    errors.headline = `한 줄 소개는 ${MAX_HEADLINE}자까지 쓸 수 있어요.`
  }

  if (githubUrl && !GITHUB_PATTERN.test(githubUrl)) {
    errors.githubUrl = 'https://github.com/아이디 형식으로 입력해 주세요.'
  }

  if (!form.desiredRoles.length && original.desiredRoles.length) {
    errors.desiredRoles = '희망 직군을 1개 이상 골라 주세요.'
  } else if (form.desiredRoles.length > MAX_DESIRED_ROLES) {
    errors.desiredRoles = `희망 직군은 ${MAX_DESIRED_ROLES}개까지 고를 수 있어요.`
  }

  return errors
}

/** 처음 값과 비교해 바뀐 필드만 요청에 담는다. 바뀐 게 없으면 빈 객체. */
export function toProfileChanges(form, original) {
  const next = {
    headline: form.headline.trim(),
    githubUrl: form.githubUrl.trim(),
    desiredRoles: form.desiredRoles,
    isDemoConsented: form.isDemoConsented,
  }
  const changes = {}

  for (const [key, value] of Object.entries(next)) {
    const before = original[key]
    const isSame = Array.isArray(value) ? value.join(',') === before.join(',') : value === before

    if (!isSame) {
      changes[key] = value
    }
  }

  return changes
}

const FIELDS = ['headline', 'githubUrl', 'desiredRoles', 'isDemoConsented']

/** 저장 실패를 칸별 문구와 칸에 붙일 수 없는 문구로 나눈다. */
export function toProfileFailure(error) {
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
