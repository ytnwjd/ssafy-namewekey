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

/** 반 구성원 목록. 반장이 먼저 온다. 루트만. */
export function fetchClassMembers(classId) {
  return client.get(`/admin/classes/${classId}/members/`)
}

/** 반장 지정(leader) · 해제(member). 루트만. */
export function updateClassMemberRole(classId, userId, role) {
  return client.patch(`/admin/classes/${classId}/members/${userId}/`, { role })
}
