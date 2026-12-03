import client from '@/api/client'

/** 피드백 보내기. 스크린샷이 있을 수 있어 FormData로 보낸다. */
export function sendFeedback(formData) {
  return client.post('/feedback/', formData)
}
