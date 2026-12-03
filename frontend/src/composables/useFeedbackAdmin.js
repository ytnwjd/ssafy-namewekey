import { ref } from 'vue'

import { fetchFeedbacks, updateFeedback } from '@/api/admin'

/** 한 페이지의 줄 수. 서버 기본값과 같다. */
export const PAGE_SIZE = 20

/** 피드백 관리 목록과 상태 · 메모 변경. 처음에는 '새로 옴'만 본다. */
export function useFeedbackAdmin() {
  const items = ref([])
  const count = ref(0)
  const page = ref(1)
  const status = ref('new')
  const classId = ref(null)
  const isLoading = ref(false)
  const error = ref(null)

  let lastRequest = 0

  async function load() {
    const request = ++lastRequest

    isLoading.value = true
    error.value = null

    try {
      const data = await fetchFeedbacks({
        status: status.value,
        classId: classId.value,
        page: page.value,
      })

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

      // 마지막 페이지의 피드백을 모두 다른 상태로 옮기면 그 페이지가 없어진다.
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

  function selectStatus(value) {
    status.value = value

    return goToPage(1)
  }

  function selectClass(value) {
    classId.value = value

    return goToPage(1)
  }

  /** 바꾼 뒤 목록을 다시 불러온다. 상태가 바뀌면 지금 탭에서 빠질 수 있다. */
  async function update(id, changes) {
    try {
      await updateFeedback(id, changes)
    } catch (failure) {
      // 그사이 지워졌으면 목록이 낡은 것이다.
      if (failure.status === 404) {
        await load()
      }

      throw failure
    }

    await load()
  }

  return {
    items,
    count,
    page,
    status,
    classId,
    isLoading,
    error,
    load,
    goToPage,
    selectStatus,
    selectClass,
    update,
  }
}
