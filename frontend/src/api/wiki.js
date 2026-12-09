import client from '@/api/client'

/** 위키 문서 하나. 볼 때마다 서버에서 조회 수가 1 오른다. */
export async function fetchWikiDocument(id, { signal } = {}) {
  return client.get(`/wiki-documents/${id}/`, { signal })
}

/** 섹션 편집. version이 서버와 다르면 409 WIKI_EDIT_CONFLICT (details.section에 최신 섹션). */
export async function updateWikiSection(documentId, sectionId, payload) {
  return client.patch(`/wiki-documents/${documentId}/sections/${sectionId}/`, payload)
}
