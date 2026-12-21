import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { effectScope, nextTick, ref } from 'vue'
import * as api from '@/api/search'
import { useSearchResults } from '@/composables/useSearchResults'

vi.mock('@/api/search', () => ({ fetchSearch: vi.fn() }))

/** 응답 시점을 테스트가 정하는 요청. abort되면 실제 axios처럼 취소 에러로 끝난다. */
function pendingRequest({ rejectOnAbort = true } = {}) {
  let resolve
  let reject
  const promise = new Promise((res, rej) => {
    resolve = res
    reject = rej
  })
  return { promise, resolve, reject, rejectOnAbort }
}

/** fetchSearch를 부를 때마다 차례로 요청 하나를 돌려준다. */
function queueRequests(...requests) {
  const calls = []
  api.fetchSearch.mockImplementation((params) => {
    const request = requests[calls.length]
    calls.push(params)
    if (request.rejectOnAbort) {
      params.signal.addEventListener('abort', () =>
        request.reject(
          Object.assign(new Error('요청을 취소했어요.'), { code: 'REQUEST_CANCELED' }),
        ),
      )
    }
    return request.promise
  })
  return calls
}

const overview = (wiki, posts = 0, jobs = 0) => ({
  query: 'q',
  type: 'all',
  sections: {
    wiki: {
      count: wiki,
      results: Array.from({ length: Math.min(wiki, 3) }, (_, i) => ({ id: i })),
    },
    posts: { count: posts, results: [] },
    jobs: { count: jobs, results: [] },
  },
})

const page = (ids, total = ids.length) => ({
  count: total,
  results: ids.map((id) => ({ id })),
})

// 대기 중인 Promise 콜백 · watch를 모두 돌린다
const settle = async () => {
  await nextTick()
  await new Promise((resolve) => setTimeout(resolve, 0))
}

describe('통합 검색 결과: 요청이 겹칠 때', () => {
  let scope
  let filters
  let search

  function start(initial) {
    filters = ref(initial)
    scope = effectScope()
    search = scope.run(() => useSearchResults(filters))
  }

  beforeEach(() => {
    vi.resetAllMocks()
  })

  afterEach(() => {
    scope?.stop()
  })

  it('검색어를 빠르게 바꾸면 이전 요청을 끊는다', async () => {
    const first = pendingRequest()
    const second = pendingRequest()
    const calls = queueRequests(first, second)

    start({ q: '카프카', type: 'all', page: 1 })
    filters.value = { q: '레디스', type: 'all', page: 1 }
    await settle()

    expect(calls[0].signal.aborted).toBe(true)
    expect(calls[1].signal.aborted).toBe(false)
  })

  it('끊긴 요청의 응답이 늦게 와도 새 결과를 덮어쓰지 않는다 (취소가 응답보다 늦은 경우)', async () => {
    // 응답이 이미 오는 중이라 취소가 먹지 않은 상황: 끊은 뒤에도 성공으로 끝난다
    const first = pendingRequest({ rejectOnAbort: false })
    const second = pendingRequest()
    queueRequests(first, second)

    start({ q: '카프카', type: 'posts', page: 1 })
    filters.value = { q: '레디스', type: 'posts', page: 1 }
    second.resolve(page([2], 1))
    await settle()
    first.resolve(page([1, 1, 1], 3))
    await settle()

    expect(search.results.value.map((item) => item.id)).toEqual([2])
    expect(search.count.value).toBe(1)
    expect(search.tabCount('posts')).toBe(1)
    expect(search.isLoading.value).toBe(false)
  })

  it('끊긴 요청이 실패로 끝나도 에러를 띄우지 않는다', async () => {
    const first = pendingRequest({ rejectOnAbort: false })
    const second = pendingRequest()
    queueRequests(first, second)

    start({ q: '카프카', type: 'all', page: 1 })
    filters.value = { q: '레디스', type: 'all', page: 1 }
    second.resolve(overview(2))
    await settle()
    first.reject(Object.assign(new Error('서버 오류'), { status: 500 }))
    await settle()

    expect(search.error.value).toBeNull()
    expect(search.totalCount.value).toBe(2)
  })

  it('새 요청이 끝나기 전에는 계속 불러오는 중이다 (옛 요청이 끝나도)', async () => {
    const first = pendingRequest({ rejectOnAbort: false })
    const second = pendingRequest()
    queueRequests(first, second)

    start({ q: '카프카', type: 'jobs', page: 1 })
    filters.value = { q: '카프카', type: 'jobs', page: 2 }
    first.resolve(page([1]))
    await settle()

    expect(search.isLoading.value).toBe(true)
    expect(search.results.value).toEqual([])

    second.resolve(page([11], 11))
    await settle()
    expect(search.isLoading.value).toBe(false)
    expect(search.results.value.map((item) => item.id)).toEqual([11])
  })

  it('페이지를 빠르게 넘기면 마지막 페이지 결과만 남는다', async () => {
    const requests = [
      pendingRequest({ rejectOnAbort: false }),
      pendingRequest({ rejectOnAbort: false }),
      pendingRequest(),
    ]
    const calls = queueRequests(...requests)

    // 사용자가 페이지 버튼을 차례로 누른 것처럼 한 번씩 반영한다
    start({ q: '면접', type: 'wiki', page: 1 })
    await settle()
    filters.value = { q: '면접', type: 'wiki', page: 2 }
    await settle()
    filters.value = { q: '면접', type: 'wiki', page: 3 }
    await settle()
    // 응답이 거꾸로 온다: 3페이지 → 2페이지 → 1페이지
    requests[2].resolve(page([21], 31))
    await settle()
    requests[1].resolve(page([11], 31))
    requests[0].resolve(page([1], 31))
    await settle()

    expect(calls.map((call) => call.page)).toEqual([1, 2, 3])
    expect(calls.slice(0, 2).every((call) => call.signal.aborted)).toBe(true)
    expect(search.results.value.map((item) => item.id)).toEqual([21])
  })

  it('전체 탭 숫자는 그 검색어의 것만 보여 준다', async () => {
    const first = pendingRequest()
    const second = pendingRequest()
    queueRequests(first, second)

    start({ q: '카프카', type: 'all', page: 1 })
    first.resolve(overview(3, 1, 0))
    await settle()
    expect(search.tabCount('all')).toBe(4)

    // 다른 검색어로 바꾸면 응답 전까지 옛 숫자를 보여 주지 않는다
    filters.value = { q: '레디스', type: 'all', page: 1 }
    await settle()
    expect(search.tabCount('all')).toBe('')
    expect(search.tabCount('wiki')).toBe('')
  })

  it('다시 시도를 눌러도 응답이 둘 다 반영되지 않고 마지막 것만 남는다', async () => {
    const first = pendingRequest({ rejectOnAbort: false })
    const second = pendingRequest()
    queueRequests(first, second)

    start({ q: '카프카', type: 'posts', page: 1 })
    search.load()
    second.resolve(page([2]))
    await settle()
    first.resolve(page([1]))
    await settle()

    expect(search.results.value.map((item) => item.id)).toEqual([2])
  })

  it('화면을 떠나면 진행 중인 요청을 끊고 늦은 응답을 반영하지 않는다', async () => {
    const first = pendingRequest({ rejectOnAbort: false })
    const calls = queueRequests(first)

    start({ q: '카프카', type: 'posts', page: 1 })
    scope.stop()
    first.resolve(page([1]))
    await settle()

    expect(calls[0].signal.aborted).toBe(true)
    expect(search.results.value).toEqual([])
  })
})
