// 마이페이지 관심 기업에서 쓰는 값 · 함수

import { firstMessage } from '@/utils/signupForm'

/** 관심 기업 최대 개수 (서버와 같음). */
export const MAX_INTEREST_COMPANIES = 10

/** 검색 결과에서 이미 담은 기업을 빼고 화면에 쓸 값만 남긴다. */
export function toCandidates(results, saved) {
  const mine = new Set(saved.map((company) => company.id))

  return results
    .filter((company) => !mine.has(company.id))
    .map(({ id, name, industry }) => ({ id, name, industry: industry ?? '' }))
}

/** 기업을 하나 더한 id 목록. 이미 있거나 가득 찼으면 null. */
export function idsWith(saved, company) {
  const ids = saved.map((item) => item.id)

  if (ids.includes(company.id) || ids.length >= MAX_INTEREST_COMPANIES) {
    return null
  }

  return [...ids, company.id]
}

/** 기업을 하나 뺀 id 목록. */
export function idsWithout(saved, company) {
  return saved.map((item) => item.id).filter((id) => id !== company.id)
}

/** 저장 실패 문구. 서버가 준 칸 오류가 있으면 그것을, 없으면 전체 문구를 쓴다. */
export function interestFailureMessage(error) {
  return firstMessage(error.details?.companyIds) || error.message
}
