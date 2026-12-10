import client from '@/api/client'

/** 위키 문서 하나. 볼 때마다 서버에서 조회 수가 1 오른다. */
export async function fetchWikiDocument(id, { signal } = {}) {
  return client.get(`/wiki-documents/${id}/`, { signal })
}

/** 섹션 편집. version이 서버와 다르면 409 WIKI_EDIT_CONFLICT (details.section에 최신 섹션). */
export async function updateWikiSection(documentId, sectionId, payload) {
  return client.patch(`/wiki-documents/${documentId}/sections/${sectionId}/`, payload)
}

/** 반 구성원의 개인 위키 목록 (최근 편집순, page 20개씩). 루트만 classId로 반을 고른다. */
export async function fetchWikiMembers({ q, classId, page, signal } = {}) {
  return client.get('/wiki-documents/', {
    // 빈 값은 undefined로 보내 쿼리에서 빠지게 한다 (classId는 client가 class_id로 바꿈)
    params: { q: q || undefined, classId: classId ?? undefined, page },
    signal,
  })
}
