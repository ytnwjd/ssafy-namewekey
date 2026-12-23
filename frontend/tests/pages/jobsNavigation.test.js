import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { h } from 'vue'
import { createMemoryHistory, createRouter, RouterView } from 'vue-router'

import * as api from '@/api/jobs'
import { fetchJobRoles } from '@/api/profiles'
import JobsView from '@/views/jobs/JobsView.vue'

import { findAll, mountPage, textOf } from '../helpers/mountPage'

vi.mock('@/api/jobs', () => ({
  fetchJobPostings: vi.fn(),
  fetchJobRecommendations: vi.fn(),
  fetchJobScraps: vi.fn(),
  createJobScrap: vi.fn(),
  deleteJobScrap: vi.fn(),
  updateJobScrapMemo: vi.fn(),
}))

vi.mock('@/api/profiles', () => ({
  fetchJobRoles: vi.fn(),
}))

vi.mock('primevue/usetoast', () => ({
  useToast: () => ({ add: vi.fn() }),
}))

vi.mock('primevue/button', async () => {
  const { h } = await import('vue')

  return {
    default: {
      props: ['label', 'type', 'disabled'],
      setup: (props) => () =>
        h(
          'button',
          {
            type: props.type,
            disabled: props.disabled,
          },
          props.label,
        ),
    },
  }
})

vi.mock('primevue/inputtext', async () => {
  const { h } = await import('vue')

  return {
    default: {
      props: ['modelValue'],
      emits: ['update:modelValue'],
      setup:
        (props, { emit }) =>
        () =>
          h('input', {
            value: props.modelValue,
            onInput: (value) => emit('update:modelValue', value),
          }),
    },
  }
})

vi.mock('primevue/select', async () => {
  const { h } = await import('vue')

  return {
    default: {
      props: ['modelValue'],
      emits: ['update:modelValue'],
      setup:
        (props, { emit }) =>
        () =>
          h('select', {
            value: props.modelValue,
            onChange: (value) => emit('update:modelValue', value),
          }),
    },
  }
})

vi.mock('primevue/paginator', async () => {
  const { h } = await import('vue')

  return {
    default: {
      props: ['first', 'rows', 'totalRecords'],
      emits: ['page'],
      setup:
        (props, { emit }) =>
        () =>
          h('paginator', {
            first: props.first,
            rows: props.rows,
            totalRecords: props.totalRecords,
            onPage: (page) => emit('page', { page: page - 1 }),
          }),
    },
  }
})

vi.mock('primevue/progressspinner', () => ({
  default: { render: () => null },
}))

vi.mock('@/components/jobs/JobPostingCard.vue', async () => {
  const { h } = await import('vue')

  return {
    default: {
      props: ['job'],
      setup: (props) => () => h('article', { 'data-job-id': props.job.id }, props.job.title),
    },
  }
})

vi.mock('@/components/jobs/JobMatchReasons.vue', () => ({
  default: { render: () => null },
}))

vi.mock('@/components/jobs/JobScrapMemo.vue', () => ({
  default: { render: () => null },
}))

vi.mock('@lucide/vue', () => ({
  Search: { render: () => null },
  RotateCcw: { render: () => null },
}))

const flush = () => new Promise((resolve) => setTimeout(resolve, 0))

function response(id = 1, count = 60) {
  return {
    results: [{ id, title: `공고 ${id}` }],
    count,
  }
}

describe('채용 목록 URL 탐색 및 필터 입력 상태', () => {
  let router
  let page

  const one = (match) => {
    const node = findAll(page.root, match)[0]
    expect(node).toBeDefined()
    return node
  }

  const query = () => router.currentRoute.value.query

  const input = () => one((node) => node.props['aria-label'] === '채용 공고 검색')

  const button = (label) => one((node) => node.tag === 'button' && textOf(node) === label)

  const paginator = () => one((node) => node.tag === 'paginator')

  const resultCount = () => textOf(one((node) => node.props.class === 'result-count'))

  const requestPages = (mock) => mock.mock.calls.map(([params]) => params.page)

  async function open(initialQuery = {}) {
    await router.push({ name: 'jobs', query: initialQuery })

    page = mountPage({ render: () => h(RouterView) }, (app) => app.use(router))

    await flush()
  }

  async function write(value) {
    input().props.onInput(value)
    await flush()
  }

  async function click(label) {
    button(label).props.onClick()
    await flush()
  }

  async function goToPage(number) {
    paginator().props.onPage(number)
    await flush()
  }

  async function apply() {
    one((node) => node.tag === 'form').props.onSubmit({
      preventDefault() {},
    })
    await flush()
  }

  beforeEach(() => {
    vi.resetAllMocks()

    api.fetchJobPostings.mockResolvedValue(response())
    api.fetchJobRecommendations.mockResolvedValue(response(2))
    api.fetchJobScraps.mockResolvedValue(response(3))

    fetchJobRoles.mockResolvedValue([])

    router = createRouter({
      history: createMemoryHistory(),
      routes: [
        {
          path: '/jobs',
          name: 'jobs',
          component: JobsView,
        },
        {
          path: '/jobs/:id',
          name: 'job-detail',
          component: { render: () => null },
        },
      ],
    })
  })

  afterEach(() => {
    page?.unmount()
    page = undefined
  })

  it('IT-01: 존재하지 않는 페이지는 URL을 보정하고 첫 페이지를 한 번만 조회한다', async () => {
    api.fetchJobPostings.mockRejectedValueOnce({
      status: 404,
    })

    await open({ page: '999', q: 'Python' })

    await vi.waitFor(() => {
      expect(query()).toEqual({ q: 'Python' })
      expect(requestPages(api.fetchJobPostings)).toEqual([999, 1])
      expect(textOf(page.root)).toContain('공고 1')
    })

    await flush()

    expect(api.fetchJobPostings).toHaveBeenCalledTimes(2)
  })

  it('IT-02: 첫 페이지의 404는 반복 조회하지 않는다', async () => {
    api.fetchJobPostings.mockRejectedValueOnce({
      status: 404,
      message: '조회 실패',
    })

    await open()

    expect(requestPages(api.fetchJobPostings)).toEqual([1])
    expect(textOf(page.root)).toContain('조회 실패')
  })

  it('IT-03: 페이지 이동 시 미적용 검색어를 유지한다', async () => {
    await open({ q: 'Python' })
    await write('Kafka')
    await goToPage(2)

    expect(input().props.value).toBe('Kafka')
    expect(query()).toEqual({ q: 'Python', page: '2' })
    expect(api.fetchJobPostings.mock.lastCall[0].q).toBe('Python')
    expect(requestPages(api.fetchJobPostings)).toEqual([1, 2])
  })

  it('IT-04: 추천 탭 이동 시 미적용 검색어를 유지한다', async () => {
    await open({ q: 'Python', page: '2' })
    await write('Kafka')
    await click('맞춤 추천')

    expect(input().props.value).toBe('Kafka')
    expect(query()).toEqual({
      q: 'Python',
      tab: 'recommended',
    })
    expect(api.fetchJobRecommendations.mock.lastCall[0]).toMatchObject({
      q: 'Python',
      page: 1,
      ordering: 'match',
    })
  })

  it('IT-05: 스크랩 탭을 왕복해도 미적용 검색어를 유지한다', async () => {
    await open({ q: 'Python' })
    await write('Kafka')
    await click('내 스크랩')

    expect(query().tab).toBe('scraps')

    const form = one((node) => node.tag === 'form')
    expect(form.style.display).toBe('none')

    await click('전체 공고')

    expect(input().props.value).toBe('Kafka')
    expect(query()).toEqual({ q: 'Python' })
    expect(form.style.display).not.toBe('none')
  })

  it('IT-06: 필터 적용은 검색어를 정규화하고 첫 페이지로 이동한다', async () => {
    await open({ q: 'Python', page: '3' })
    await write('  Kafka  ')
    await apply()

    expect(query()).toEqual({ q: 'Kafka' })
    expect(input().props.value).toBe('Kafka')
    expect(requestPages(api.fetchJobPostings)).toEqual([3, 1])
    expect(api.fetchJobPostings.mock.lastCall[0].q).toBe('Kafka')
  })

  it('IT-07: 필터 초기화는 입력값과 URL을 기본값으로 복원한다', async () => {
    await open({
      q: 'Python',
      careerType: 'new',
      skills: 'python',
      ordering: 'deadline',
      page: '2',
    })

    await write('Kafka')
    await click('초기화')

    expect(query()).toEqual({})
    expect(input().props.value).toBe('')
    expect(api.fetchJobPostings.mock.lastCall[0]).toEqual({
      page: 1,
      ordering: 'latest',
      isClosed: false,
    })
  })

  it('IT-08: 스크랩 정렬 변경은 첫 페이지로 이동한다', async () => {
    await open({ tab: 'scraps', page: '3' })

    const select = one((node) => node.props['aria-label'] === '스크랩 정렬 기준')

    select.props.onChange('deadline_at')
    await flush()

    expect(query()).toEqual({
      tab: 'scraps',
      scrapOrdering: 'deadline_at',
    })
    expect(requestPages(api.fetchJobScraps)).toEqual([3, 1])
    expect(api.fetchJobScraps.mock.lastCall[0]).toEqual({
      page: 1,
      ordering: 'deadline_at',
    })
  })

  it('IT-09: 동일 탭 재선택은 페이지와 요청 횟수를 유지한다', async () => {
    await open({ page: '3' })
    await click('전체 공고')

    expect(query()).toEqual({ page: '3' })
    expect(requestPages(api.fetchJobPostings)).toEqual([3])
  })

  it('IT-10: 탭 변경 중에는 이전 탭의 목록과 건수를 표시하지 않는다', async () => {
    await open({ page: '2' })

    expect(resultCount()).toContain('60')

    const pending = Promise.withResolvers()
    api.fetchJobRecommendations.mockReturnValueOnce(pending.promise)

    await click('맞춤 추천')

    expect(query()).toEqual({ tab: 'recommended' })
    expect(resultCount()).toContain('0건')
    expect(findAll(page.root, (node) => node.tag === 'article')).toHaveLength(0)
    expect(textOf(page.root)).toContain('채용 공고를 불러오는 중입니다.')

    pending.resolve(response(2, 42))
    await flush()

    expect(resultCount()).toContain('42')
    expect(textOf(page.root)).toContain('공고 2')
  })

  it('IT-11: 늦게 도착한 이전 페이지의 404는 최신 URL을 변경하지 않는다', async () => {
    const pending = Promise.withResolvers()
    api.fetchJobPostings.mockReturnValueOnce(pending.promise)

    await open({ page: '999' })

    await router.push({
      name: 'jobs',
      query: { q: 'Kafka', page: '2' },
    })
    await flush()

    pending.reject({ status: 404 })
    await flush()

    expect(query()).toEqual({ q: 'Kafka', page: '2' })
    expect(requestPages(api.fetchJobPostings)).toEqual([999, 2])
    expect(textOf(page.root)).toContain('공고 1')
  })

  it('IT-12: 브라우저 뒤로 가기는 이전 적용 필터를 복원한다', async () => {
    await open({ q: 'Python' })
    await write('Kafka')
    await apply()

    expect(query()).toEqual({ q: 'Kafka' })

    const returned = new Promise((resolve) => {
      const remove = router.afterEach(() => {
        remove()
        resolve()
      })
    })

    router.back()
    await returned
    await flush()

    expect(query()).toEqual({ q: 'Python' })
    expect(input().props.value).toBe('Python')
    expect(api.fetchJobPostings.mock.lastCall[0].q).toBe('Python')
  })
})
