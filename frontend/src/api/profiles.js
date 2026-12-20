import client from '@/api/client'

// 목록과 페이지 응답을 모두 받는다.
const toList = (data) => (Array.isArray(data) ? data : (data?.results ?? []))

/** 직군 목록. 표시 순서대로 온다. */
export async function fetchJobRoles() {
  return toList(await client.get('/job-roles/', { skipAuth: true }))
}

/** 이름 · 별칭으로 스킬을 찾는다. */
export async function searchSkills(query, { signal } = {}) {
  return toList(await client.get('/skills/', { params: { q: query }, skipAuth: true, signal }))
}

/** 마이페이지 기본 정보. */
export function fetchMyProfile({ signal } = {}) {
  return client.get('/users/me/profile/', { signal })
}

/** 기본 정보 수정. 보낸 필드만 바뀌고 바뀐 기본 정보 전체가 온다. */
export function updateMyProfile(changes) {
  return client.patch('/users/me/profile/', changes)
}

/** 관심 기업 저장. 보낸 기업 id 목록으로 전체를 바꾸고 바뀐 기본 정보 전체가 온다. */
export function saveMyInterestCompanies(companyIds) {
  return client.put('/users/me/interest-companies/', { companyIds })
}

/** 프로필 사진 변경. 서버가 256px 정사각 WebP로 바꿔 저장하고 바뀐 기본 정보 전체를 돌려준다. */
export function uploadProfileImage(file) {
  const formData = new FormData()

  formData.append('image', file)

  return client.put('/users/me/profile-image/', formData)
}

/** 프로필 사진 삭제. 이름 첫 글자 아바타로 돌아간다. */
export function deleteProfileImage() {
  return client.delete('/users/me/profile-image/')
}

/** 보유 기술 추가. 내 위키 취준 현황 아래에 그 기술의 하위 섹션도 생긴다. 바뀐 기본 정보 전체가 온다. */
export function addMySkill(skillSlug, level) {
  return client.post('/users/me/skills/', { skill_slug: skillSlug, level })
}

/** 보유 기술 숙련도 변경. 바뀐 기본 정보 전체가 온다. */
export function updateMySkill(slug, level) {
  return client.patch(`/users/me/skills/${encodeURIComponent(slug)}/`, { level })
}

/** 보유 기술 삭제. 위키 하위 섹션은 남는다. 바뀐 기본 정보 전체가 온다. */
export function deleteMySkill(slug) {
  return client.delete(`/users/me/skills/${encodeURIComponent(slug)}/`)
}

export function fetchRecommendedRoles({ signal } = {}) {
  return client.get('/users/me/recommended-roles/', { signal })
}
