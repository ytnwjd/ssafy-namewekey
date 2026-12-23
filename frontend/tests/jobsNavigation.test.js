import { describe, expect, it } from 'vitest'
import { createMemoryHistory, createRouter } from 'vue-router'
import { DEFAULT_JOB_FILTERS } from '@/utils/jobs'
import { readJobsQuery, sameJobFilters, writeJobsQuery } from '@/utils/jobsNavigation'

describe('채용 목록 적용 필터 비교', () => {
  it('페이지 이동은 적용 필터를 변경하지 않는다', () => {
    const current = readJobsQuery({ q: 'Python', page: '2' })
    const next = readJobsQuery({ q: 'Python', page: '3' })

    expect(current.filters).not.toBe(next.filters)
    expect(sameJobFilters(current.filters, next.filters)).toBe(true)
  })

  it.each(['recommended', 'scraps'])('%s 탭 이동은 적용 필터를 변경하지 않는다', (tab) => {
    const current = readJobsQuery({ q: 'Python', skills: 'kafka' })
    const next = readJobsQuery({ q: 'Python', skills: 'kafka', tab })

    expect(sameJobFilters(current.filters, next.filters)).toBe(true)
  })

  it('스크랩 정렬 변경은 일반 적용 필터를 변경하지 않는다', () => {
    const current = readJobsQuery({ tab: 'scraps', q: 'Python' })
    const next = readJobsQuery({
      tab: 'scraps',
      q: 'Python',
      scrapOrdering: 'deadline_at',
    })

    expect(sameJobFilters(current.filters, next.filters)).toBe(true)
  })

  it.each([
    { q: 'Kafka' },
    { location: '서울' },
    { careerType: 'new' },
    { jobRole: 'backend' },
    { skills: 'python' },
    { isClosed: true },
    { ordering: 'deadline' },
  ])('실제 필터 변경을 감지한다: %j', (overrides) => {
    const current = { ...DEFAULT_JOB_FILTERS }
    const next = { ...current, ...overrides }

    expect(sameJobFilters(current, next)).toBe(false)
  })

  it('초기화에 따른 필터 변경을 감지한다', () => {
    const current = readJobsQuery({ q: 'Python', careerType: 'new' })
    const next = readJobsQuery({})

    expect(sameJobFilters(current.filters, next.filters)).toBe(false)
  })

  it('404 페이지 보정은 적용 필터를 변경하지 않는다', () => {
    const current = readJobsQuery({ q: 'Python', page: '999' })
    const next = readJobsQuery({ q: 'Python' })

    expect(sameJobFilters(current.filters, next.filters)).toBe(true)
  })
})

describe('채용 목록 URL 상태', () => {
  it('검색, 필터, 정렬, 탭, 페이지를 왕복 복원한다', () => {
    const state = {
      tab: 'recommended',
      page: 3,
      filters: {
        q: '데이터 & AI',
        location: '서울',
        careerType: 'new',
        jobRole: 'data',
        skills: 'python,kafka',
        isClosed: true,
        ordering: 'deadline',
      },
      scrapOrdering: 'deadline_at',
    }
    expect(readJobsQuery(writeJobsQuery(state))).toEqual(state)
  })

  it('기본 상태와 초기화는 빈 쿼리를 사용한다', () => {
    const state = readJobsQuery({})
    expect(state.filters).toEqual(DEFAULT_JOB_FILTERS)
    expect(state.tab).toBe('all')
    expect(state.page).toBe(1)
    expect(writeJobsQuery(state)).toEqual({})
  })

  it.each(['0', '-2', '1.5', 'abc', '99999999999999999999', null, ['2']])(
    '잘못된 페이지 %s는 첫 페이지로 복구한다',
    (page) => expect(readJobsQuery({ page }).page).toBe(1),
  )

  it('스크랩 탭과 정렬을 복원한다', () => {
    const state = readJobsQuery({ tab: 'scraps', page: '2', scrapOrdering: 'deadline_at' })
    expect(writeJobsQuery(state)).toEqual({
      tab: 'scraps',
      page: '2',
      scrapOrdering: 'deadline_at',
    })
  })

  it('직접 접근과 잘못된 값을 안전하게 처리한다', () => {
    expect(readJobsQuery({ tab: 'unknown', ordering: 'bad', isClosed: ['true'] })).toEqual(
      readJobsQuery({}),
    )
  })
})

it('상세 이동과 브라우저 뒤로 가기에서 목록 URL을 복원한다', async () => {
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: '/jobs', name: 'jobs', component: {} },
      { path: '/jobs/:id', name: 'job-detail', component: {} },
    ],
  })
  const state = readJobsQuery({
    q: '데이터',
    tab: 'scraps',
    page: '3',
    scrapOrdering: 'deadline_at',
  })
  await router.push({ name: 'jobs', query: writeJobsQuery(state) })
  const listUrl = router.currentRoute.value.fullPath
  await router.push({
    name: 'job-detail',
    params: { id: 1 },
    query: router.currentRoute.value.query,
  })
  const returned = new Promise((resolve) => {
    const remove = router.afterEach(() => {
      remove()
      resolve()
    })
  })
  router.back()
  await returned
  expect(router.currentRoute.value.fullPath).toBe(listUrl)
  expect(readJobsQuery(router.currentRoute.value.query)).toEqual(state)
  await router.push({
    name: 'job-detail',
    params: { id: 1 },
    query: router.currentRoute.value.query,
  })
  await router.push({
    name: 'jobs',
    query: writeJobsQuery(readJobsQuery(router.currentRoute.value.query)),
  })
  expect(router.currentRoute.value.fullPath).toBe(listUrl)
})
