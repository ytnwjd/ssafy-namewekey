import { computed, onScopeDispose, ref, watch } from 'vue'

import { fetchSearch } from '@/api/search'
import { PAGE_SIZE, SEARCH_KINDS } from '@/utils/search'

/**
 * 통합 검색 결과 상태. filters(검색어 · 탭 · 페이지)가 바뀔 때마다 다시 불러온다.
 * 검색어 · 탭 · 페이지를 빠르게 바꾸면 이전 요청을 끊어, 늦게 온 옛 결과가 덮어쓰지 않게 한다.
 */
export function useSearchResults(filters) {
  // 전체 탭: { wiki: { count, results }, ... } / 종류 탭: 그 종류의 결과와 찾은 수
  const sections = ref({})
  const results = ref([])
  const count = ref(0)
  // 탭 옆 숫자. 검색어마다 따로 알아야 해서 검색어와 같이 둔다
  const tabCounts = ref({ q: '', counts: {} })
  const isLoading = ref(false)
  const error = ref(null)

  let controller = null

  async function load() {
    const { q, type, page } = filters.value

    controller?.abort()
    sections.value = {}
    results.value = []
    count.value = 0
    error.value = null

    if (!q) {
      isLoading.value = false
      return
    }

    controller = new AbortController()
    const { signal } = controller
    isLoading.value = true

    try {
      const data = await fetchSearch({ q, type, page, pageSize: PAGE_SIZE, signal })
      // 끊은 뒤에 도착한 응답(취소가 응답보다 늦은 경우)은 버린다. 새 요청의 결과를 덮어쓰면 안 된다
      if (signal.aborted) {
        return
      }

      if (type === 'all') {
        sections.value = data.sections
        tabCounts.value = {
          q,
          counts: Object.fromEntries(
            Object.entries(data.sections).map(([kind, section]) => [kind, section.count]),
          ),
        }
      } else {
        results.value = data.results
        count.value = data.count
        // 종류 탭으로 바로 들어왔으면 그 탭 숫자만 안다
        if (tabCounts.value.q !== q) {
          tabCounts.value = { q, counts: {} }
        }
        tabCounts.value.counts[type] = data.count
      }
    } catch (failure) {
      if (signal.aborted) {
        return
      }
      error.value = failure
    } finally {
      if (!signal.aborted) {
        isLoading.value = false
      }
    }
  }

  const totalCount = computed(() =>
    Object.values(sections.value).reduce((sum, section) => sum + section.count, 0),
  )

  /** 탭 이름 옆 숫자. 모르면 빈 문자열 */
  function tabCount(type) {
    const { q, counts } = tabCounts.value
    if (q !== filters.value.q) {
      return ''
    }
    if (type === 'all') {
      // 모든 종류의 수를 알 때만 합을 보여 준다
      const values = SEARCH_KINDS.map((kind) => counts[kind.value])
      return values.every(Number.isInteger) ? values.reduce((sum, value) => sum + value, 0) : ''
    }
    return counts[type] ?? ''
  }

  watch(filters, load, { immediate: true })

  onScopeDispose(() => controller?.abort())

  return { sections, results, count, totalCount, isLoading, error, load, tabCount }
}
 