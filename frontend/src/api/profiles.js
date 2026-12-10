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
