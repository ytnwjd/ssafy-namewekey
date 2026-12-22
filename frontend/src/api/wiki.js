import client from '@/api/client'

/**
 * 위키 문서 하나. 볼 때마다 서버에서 조회 수가 1 오른다.
 * 섹션 편집 화면은 purpose: 'edit'로 불러 조회 수를 올리지 않는다.
 */
export async function fetchWikiDocument(id, { signal, purpose } = {}) {
  return client.get(`/wiki-documents/${id}/`, { signal, params: purpose ? { purpose } : undefined })
}

// 저장 중에는 편집 화면을 떠날 수 없으므로 응답을 끝없이 기다리지 않는다
export const SECTION_SAVE_TIMEOUT_MS = 30_000

/** 섹션 편집. version이 서버와 다르면 409 WIKI_EDIT_CONFLICT (details.section에 최신 섹션). */
export async function updateWikiSection(documentId, sectionId, payload) {
  return client.patch(`/wiki-documents/${documentId}/sections/${sectionId}/`, payload, {
    timeout: SECTION_SAVE_TIMEOUT_MS,
  })
}

/** 반 구성원의 개인 위키 목록 (이름순, page 20개씩). 루트만 classId로 반을 고른다. */
export async function fetchWikiMembers({ q, classId, page, signal } = {}) {
  return client.get('/wiki-documents/', {
    // 빈 값은 undefined로 보내 쿼리에서 빠지게 한다 (classId는 client가 class_id로 바꿈)
    params: { q: q || undefined, classId: classId ?? undefined, page },
    signal,
  })
}

/** 편집 이력. 최근 편집부터 30개씩. sectionId를 주면 그 섹션만, cursor는 앞 응답 next에서 꺼낸 값. */
export async function fetchWikiRevisions(documentId, { sectionId, cursor, signal } = {}) {
  const params = {}

  if (sectionId) {
    params.sectionId = sectionId
  }

  if (cursor) {
    params.cursor = cursor
  }

  return client.get(`/wiki-documents/${documentId}/revisions/`, { params, signal })
}

/** 같은 섹션 두 버전 비교. 숨긴 버전 · 숨긴 섹션의 버전은 body가 null. */
export async function fetchWikiCompare(documentId, fromId, toId, { signal } = {}) {
  return client.get(`/wiki-documents/${documentId}/revisions/compare/`, {
    params: { from: fromId, to: toId },
    signal,
  })
}

/** 취준 현황 아래에 하위 섹션 추가 (개인 위키 주인만). 만든 섹션을 돌려준다. */
export async function createWikiSection(documentId, { parentId, heading, body = '' }) {
  return client.post(`/wiki-documents/${documentId}/sections/`, { parentId, heading, body })
}

/** 사용자가 추가한 섹션을 편집 이력과 함께 지운다 (개인 위키 주인만). */
export async function deleteWikiSection(documentId, sectionId) {
  return client.delete(`/wiki-documents/${documentId}/sections/${sectionId}/`)
}

/**
 * 한 상위 섹션의 하위 섹션 순서 변경. sectionIds는 그 하위 섹션 전부.
 * 그사이 추가 · 삭제돼 목록이 다르면 400 WIKI_SECTION_ORDER_INVALID.
 */
export async function reorderWikiSections(documentId, sectionIds) {
  return client.put(`/wiki-documents/${documentId}/sections/order/`, { sectionIds })
}

/** 편집 이력의 버전 하나 숨기기. 섹션의 최신 버전은 409 WIKI_REVISION_LATEST. */
export async function hideWikiRevision(documentId, revisionId) {
  return client.post(`/wiki-documents/${documentId}/revisions/${revisionId}/hide/`)
}
