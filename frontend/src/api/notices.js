import client from '@/api/client'

/** 게시 중인 공지. 모든 반 공지와 내 반 공지, 고정 먼저 · 최신순. */
export function fetchNotices({ pageSize, signal } = {}) {
  return client.get('/notices/', { params: { page_size: pageSize }, signal })
}
