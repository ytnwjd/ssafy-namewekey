import { ref, onScopeDispose } from 'vue'
import {
  fetchJobPostings,
  fetchJobRecommendations,
  fetchJobScraps,
  createJobScrap,
  deleteJobScrap,
  updateJobScrapMemo,
} from '@/api/jobs'
import { DEFAULT_JOB_FILTERS } from '@/utils/jobs'

export const PAGE_SIZE = 20

export function useJobs() {
  const items = ref([])
  const count = ref(0)
  const page = ref(1)
  const activeTab = ref('all')
  const isLoading = ref(false)
  const isSubmitting = ref(false)
  const error = ref(null)

  const filters = ref({ ...DEFAULT_JOB_FILTERS })

  const scrapOrdering = ref('-created_at')

  let controller = null
  let requestId = 0
  let disposed = false

  function buildParams() {
    const params = {
      page: page.value,
    }

    if (activeTab.value === 'scraps') {
      return {
        ...params,
        ordering: scrapOrdering.value,
      }
    }

    for (const [key, value] of Object.entries(filters.value)) {
      if (value !== '' && value !== null && value !== undefined) {
        params[key] = value
      }
    }

    if (activeTab.value === 'recommended') {
      params.ordering = 'match'
      params.isClosed = false
    }

    return params
  }

  async function loadJobs() {
    if (disposed) return

    controller?.abort()
    controller = new AbortController()

    const currentRequest = ++requestId
    const options = { signal: controller.signal }

    isLoading.value = true
    error.value = null

    try {
      const params = buildParams()
      let result

      switch (activeTab.value) {
        case 'recommended':
          result = await fetchJobRecommendations(params, options)
          break

        case 'scraps':
          result = await fetchJobScraps(params, options)
          break

        default:
          result = await fetchJobPostings(params, options)
      }

      if (currentRequest !== requestId || disposed) return

      items.value = result.results
      count.value = result.count
    } catch (err) {
      if (currentRequest !== requestId || disposed) return
      if (err.code === 'REQUEST_CANCELED') return

      if (err.status === 404 && page.value > 1) {
        page.value = 1
        return loadJobs()
      }

      items.value = []
      count.value = 0
      error.value = err
    } finally {
      if (currentRequest === requestId && !disposed) {
        isLoading.value = false
      }
    }
  }

  function changeTab(tab) {
    if (activeTab.value === tab) return

    activeTab.value = tab
    page.value = 1
    items.value = []
    count.value = 0

    return loadJobs()
  }

  function applyFilters(values) {
    filters.value = {
      ...filters.value,
      ...values,
    }

    page.value = 1
    return loadJobs()
  }

  function changeScrapOrdering(ordering) {
    scrapOrdering.value = ordering
    page.value = 1

    return loadJobs()
  }

  function goToPage(nextPage) {
    page.value = nextPage
    return loadJobs()
  }

  async function toggleScrap(job) {
    if (isSubmitting.value) return false

    isSubmitting.value = true

    try {
      if (job.isScrapped) {
        await deleteJobScrap(job.id)
      } else {
        await createJobScrap(job.id)
      }

      await loadJobs()
      return true
    } finally {
      isSubmitting.value = false
    }
  }

  async function saveMemo(jobId, memo) {
    if (isSubmitting.value) return false

    isSubmitting.value = true

    try {
      await updateJobScrapMemo(jobId, memo)
      await loadJobs()
      return true
    } finally {
      isSubmitting.value = false
    }
  }

  onScopeDispose(() => {
    disposed = true
    requestId += 1
    controller?.abort()
  })

  return {
    items,
    count,
    page,
    activeTab,
    filters,
    scrapOrdering,
    isLoading,
    isSubmitting,
    error,
    loadJobs,
    changeTab,
    applyFilters,
    changeScrapOrdering,
    goToPage,
    toggleScrap,
    saveMemo,
  }
}
