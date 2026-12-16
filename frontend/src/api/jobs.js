import client from '@/api/client'

// 전체 채용 공고 조회
export function fetchJobPostings(params = {}, { signal } = {}) {
  return client.get('/jobs/', { params, signal })
}

// 채용 공고 상세 조회
export function fetchJobPosting(id, { signal } = {}) {
  return client.get(`/jobs/${id}/`, { signal })
}

// 맞춤 추천 공고 조회
export function fetchJobRecommendations(params = {}, { signal } = {}) {
  return client.get('/jobs/recommended/', { params, signal })
}

// 내 스크랩 목록 조회
export function fetchJobScraps(params = {}, { signal } = {}) {
  return client.get('/users/me/scraps/', { params, signal })
}

// 스크랩 등록
export function createJobScrap(id) {
  return client.post(`/jobs/${id}/scrap/`)
}

// 스크랩 해제
export function deleteJobScrap(id) {
  return client.delete(`/jobs/${id}/scrap/`)
}

// 스크랩 메모 수정
export function updateJobScrapMemo(id, memo) {
  return client.patch(`/jobs/${id}/scrap/`, { memo })
}
