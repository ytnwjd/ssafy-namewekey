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
