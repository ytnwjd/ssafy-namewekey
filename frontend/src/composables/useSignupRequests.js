import { ref } from 'vue'

import { approveSignup, fetchSignupRequests, rejectSignup } from '@/api/admin'

/** 한 페이지의 줄 수. 서버 기본값과 같다. */
export const PAGE_SIZE = 20

/** 가입 승인 대기 목록과 승인 · 거절. */
export function useSignupRequests() {
  const items = ref([])
  const count = ref(0)
  const page = ref(1)
  const classId = ref(null)
  const isLoading = ref(false)
  const error = ref(null)

  let lastRequest = 0

  async function load() {
    const request = ++lastRequest

    isLoading.value = true
    error.value = null

    try {
      const data = await fetchSignupRequests({ classId: classId.value, page: page.value })

      // 늦게 온 이전 요청의 결과로 덮어쓰지 않는다.
      if (request !== lastRequest) {
        return
      }

      items.value = data.results
      count.value = data.count
    } catch (failure) {
      if (request !== lastRequest) {
        return
      }

      // 마지막 페이지의 신청을 모두 처리하면 그 페이지가 없어진다.
      if (failure.status === 404 && page.value > 1) {
        page.value = 1

        return load()
      }

      items.value = []
      count.value = 0
      error.value = failure
    } finally {
      if (request === lastRequest) {
        isLoading.value = false
      }
    }
  }

  function goToPage(value) {
    page.value = value

    return load()
  }

  function selectClass(value) {
    classId.value = value

    return goToPage(1)
  }

  async function decide(request) {
    try {
      await request()
    } catch (failure) {
      // 다른 관리자가 먼저 처리했으면 목록이 낡은 것이다.
      if (failure.status === 404 || failure.status === 409) {
        await load()
      }

      throw failure
    }

    await load()
  }

  const approve = (id) => decide(() => approveSignup(id))
  const reject = (id, reason) => decide(() => rejectSignup(id, reason))

  return {
    items,
    count,
    page,
    classId,
    isLoading,
    error,
    load,
    goToPage,
    selectClass,
    approve,
    reject,
  }
}
