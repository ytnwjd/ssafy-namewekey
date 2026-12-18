import client from '@/api/client'

/** 메인 커뮤니티 위젯 (브리핑 · 최근 자료 · 최근 위키 편집 · 우리 반 친구들) 한 번에. */
export function fetchCommunity({ signal } = {}) {
  return client.get('/main/community/', { signal })
}
