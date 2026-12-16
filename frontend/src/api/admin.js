import client from '@/api/client'

/** 가입 승인 대기 목록. classId가 없으면 볼 수 있는 모든 반. */
export function fetchSignupRequests({ classId, page }) {
  return client.get('/admin/signup-requests/', { params: { classId: classId ?? undefined, page } })
}

/** 가입 승인. */
export function approveSignup(id) {
  return client.post(`/admin/signup-requests/${id}/decision/`, { decision: 'approve' })
}

/** 가입 거절. 사유는 신청자에게 그대로 보인다. */
export function rejectSignup(id, rejectedReason) {
  return client.post(`/admin/signup-requests/${id}/decision/`, {
    decision: 'reject',
    rejectedReason,
  })
}

/** 피드백 목록. status · classId가 없으면 전체. 루트만. */
export function fetchFeedbacks({ status, classId, page }) {
  return client.get('/admin/feedback/', {
    params: { status: status ?? undefined, classId: classId ?? undefined, page },
  })
}

/** 피드백 처리 상태 · 메모 변경. 보낸 값만 바뀐다. */
export function updateFeedback(id, { status, adminMemo }) {
  return client.patch(`/admin/feedback/${id}/`, { status, adminMemo })
}

/** 피드백 스크린샷 파일. 토큰이 필요해 img 주소 대신 Blob으로 받는다. */
export function fetchFeedbackScreenshot(id, { signal } = {}) {
  return client.get(`/admin/feedback/${id}/screenshot/`, { responseType: 'blob', signal })
}

/** 금칙어 목록. 반장은 모든 반 단어와 자기 반 단어, 루트는 전체. */
export function fetchBannedWords({ page }) {
  return client.get('/admin/banned-words/', { params: { page } })
}

/** 금칙어 추가. classId는 루트만 쓰고, null이면 모든 반에 적용된다. */
export function createBannedWord({ word, classId }) {
  return client.post('/admin/banned-words/', { word, classId })
}

/** 금칙어 삭제. */
export function deleteBannedWord(id) {
  return client.delete(`/admin/banned-words/${id}/`)
}

/** 반 구성원 목록. 반장이 먼저 온다. 루트만. */
export function fetchClassMembers(classId) {
  return client.get(`/admin/classes/${classId}/members/`)
}

/** 반장 지정(leader) · 해제(member). 루트만. */
export function updateClassMemberRole(classId, userId, role) {
  return client.patch(`/admin/classes/${classId}/members/${userId}/`, { role })
}

/** 공지 관리 목록. 반장은 모든 반 공지와 자기 반 공지, 루트는 전체 (classId로 반 고르기). */
export function fetchAdminNotices({ isActive, classId, page }) {
  return client.get('/admin/notices/', {
    params: { isActive: isActive ?? undefined, classId: classId ?? undefined, page },
  })
}

/** 공지 등록. classId는 루트만 쓰고, null이면 모든 반 공지. */
export function createNotice({ classId, title, body, isPinned }) {
  return client.post('/admin/notices/', { classId, title, body, isPinned })
}

/** 공지 수정 · 고정 · 내리기. 보낸 값만 바뀐다. */
export function updateNotice(id, changes) {
  return client.patch(`/admin/notices/${id}/`, changes)
}

/** 채팅방 관리 목록. 반장은 자기 반, 루트는 전체 (classId로 반 고르기). */
export function fetchAdminChatRooms({ classId, page }) {
  return client.get('/admin/chat-rooms/', { params: { classId: classId ?? undefined, page } })
}

/** 채팅방 만들기. classId는 루트만 쓰고, 반장은 서버가 자기 반으로 넣는다. */
export function createChatRoom({ classId, roomType, name, description, companyId, isDefault }) {
  return client.post('/admin/chat-rooms/', {
    classId,
    roomType,
    name,
    description,
    companyId,
    isDefault,
  })
}

/** 채팅방 이름 · 설명 · 닫기. 보낸 값만 바뀐다. */
export function updateChatRoom(id, changes) {
  return client.patch(`/admin/chat-rooms/${id}/`, changes)
}

/** 기업방에 고를 기업. 이름 일부로 찾고 20개까지. */
export function fetchCompanyOptions(q, { signal } = {}) {
  return client.get('/admin/companies/', { params: { q }, signal })
}
