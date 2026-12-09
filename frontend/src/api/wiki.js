import client from '@/api/client'

/** 위키 문서 하나. 볼 때마다 서버에서 조회 수가 1 오른다. */
export async function fetchWikiDocument(id, { signal } = {}) {
  return client.get(`/wiki-documents/${id}/`, { signal })
}
