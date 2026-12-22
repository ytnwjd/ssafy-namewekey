import client from '@/api/client'

/** 자료 목록. params: category · tag · q · ordering · status(draft면 내 임시 저장 글) · page */
export function fetchPosts(params = {}, { signal } = {}) {
  return client.get('/posts/', { params, signal })
}

/** 자료 상세. 볼 때마다 조회 수가 1 오른다. */
export function fetchPost(id, { signal } = {}) {
  return client.get(`/posts/${id}/`, { signal })
}

/** 자료 작성. status=draft면 임시 저장 */
export function createPost(payload) {
  return client.post('/posts/', payload)
}

/** 자료 수정. 보낸 필드만 바뀐다. */
export function updatePost(id, payload) {
  return client.patch(`/posts/${id}/`, payload)
}

/** 자료 삭제 (작성자 · 그 반 반장 · 루트) */
export function deletePost(id) {
  return client.delete(`/posts/${id}/`)
}

/** 좋아요 누르기. 이미 눌렀으면 그대로. data: liked · like_count */
export function likePost(id) {
  return client.post(`/posts/${id}/like/`)
}

/** 좋아요 취소. 누른 적 없으면 그대로. data: liked · like_count */
export function unlikePost(id) {
  return client.delete(`/posts/${id}/like/`)
}

/** 자료 AI 오늘 사용량. data: draft · tags 각각 { used, limit } */
export function fetchPostAiUsage({ signal } = {}) {
  return client.get('/posts/ai/usage/', { signal })
}

/** AI 초안. 메모로 제목 · 본문 · 태그를 만든다 (저장하지 않음). data: title · body · tags · usage */
export function createPostAiDraft(payload) {
  return client.post('/posts/ai/draft/', payload)
}

/** 태그 추천. 지금 제목 · 본문으로 태그 3~5개. data: tags · usage */
export function suggestPostTags(payload) {
  return client.post('/posts/ai/tags/', payload)
}
