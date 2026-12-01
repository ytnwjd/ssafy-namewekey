import client from '@/api/client'

/** 반 목록. */
export function fetchClasses() {
  return client.get('/classes/', { skipAuth: true })
}
