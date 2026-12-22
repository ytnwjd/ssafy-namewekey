import { describe, expect, it } from 'vitest'
import { effectScope } from 'vue'

import { useWidgetData } from '@/composables/useWidgetData'
import {
  briefingSummary,
  dDayLabel,
  daysLeft,
  filterClassmates,
  loadUpcomingScraps,
  primaryRoleName,
  upcomingDeadlines,
  wikiEditMessage,
} from '@/utils/main'

function deferred() {
  let resolve
  let reject
  const promise = new Promise((res, rej) => {
    resolve = res
    reject = rej
  })
  return { promise, resolve, reject }
}

const card = (name, ...roles) => ({
  id: name,
  owner: { name, desiredRoles: roles.map((slug) => ({ slug, name: slug })) },
})

describe('우리 반 친구들 직군 필터', () => {
  const classmates = [card('가', 'backend'), card('나', 'frontend', 'backend'), card('다')]

  it('전체면 그대로, 직군이면 1~3지망 어디든 있는 친구만', () => {
    expect(filterClassmates(classmates, '')).toHaveLength(3)
    expect(filterClassmates(classmates, 'backend').map((item) => item.id)).toEqual(['가', '나'])
    expect(filterClassmates(classmates, 'ai')).toEqual([])
  })

  it('카드 아래에는 1지망 직군, 없으면 빈 값', () => {
    expect(primaryRoleName(classmates[1].owner)).toBe('frontend')
    expect(primaryRoleName(classmates[2].owner)).toBe('')
  })
})

describe('스크랩 마감 임박', () => {
  const now = new Date(2026, 11, 13, 22, 0)
  const job = (id, deadlineAt, extra = {}) => ({ id, deadlineAt, isClosed: false, ...extra })

  it('남은 날은 시각이 아니라 날짜로 센다', () => {
    expect(daysLeft(new Date(2026, 11, 13, 23, 59), now)).toBe(0)
    expect(daysLeft(new Date(2026, 11, 14, 0, 1), now)).toBe(1)
    expect(dDayLabel(0)).toBe('D-DAY')
    expect(dDayLabel(3)).toBe('D-3')
  })

  it('지난 · 마감 · 상시 · 마감일 없는 공고는 빼고 가까운 순으로 자른다', () => {
    const scraps = [
      job(1, new Date(2026, 11, 20)),
      job(2, new Date(2026, 11, 12)),
      job(3, new Date(2026, 11, 15)),
      job(4, new Date(2026, 11, 14), { isClosed: true }),
      job(5, null),
      job(6, new Date(2026, 11, 16), { isAlwaysOpen: true }),
      job(7, new Date(2026, 11, 13, 23)),
    ]

    const result = upcomingDeadlines(scraps, { now, limit: 2 })

    expect(result.map((item) => [item.id, item.daysLeft])).toEqual([
      [7, 0],
      [3, 2],
    ])
  })
})

describe('브리핑 요약', () => {
  it('숫자가 있으면 요약, 없으면 시작을 권한다', () => {
    expect(briefingSummary({ newPostCount: 2, wikiEditCount: 5, classmateCount: 9 })).toBe(
      '이번 주 새 자료 2개, 오늘 위키 편집 5번이 있었어요.',
    )
    expect(briefingSummary({ newPostCount: 0, wikiEditCount: 0, classmateCount: 9 })).toContain(
      '9명',
    )
    expect(briefingSummary(null)).toBe('')
  })
})

describe('useWidgetData', () => {
  function setup(load) {
    const scope = effectScope()
    const widget = scope.run(() => useWidgetData(load, { immediate: false }))
    return { scope, widget }
  }

  it('성공하면 data, 실패하면 error 메시지를 남기고 다시 시도할 수 있다', async () => {
    let fail = true
    const { scope, widget } = setup(async () => {
      if (fail) {
        throw new Error('네트워크 오류')
      }
      return { ok: true }
    })

    await widget.reload()
    expect(widget.error.value).toBe('네트워크 오류')
    expect(widget.isLoading.value).toBe(false)

    fail = false
    await widget.reload()
    expect(widget.error.value).toBe('')
    expect(widget.data.value).toEqual({ ok: true })
    scope.stop()
  })

  it('다시 부르면 앞 요청 결과는 버린다', async () => {
    const first = deferred()
    const second = deferred()
    const calls = [first, second]
    const signals = []
    const { scope, widget } = setup((signal) => {
      signals.push(signal)
      return calls.shift().promise
    })

    const firstRun = widget.reload()
    const secondRun = widget.reload()
    second.resolve('새 값')
    await secondRun
    first.resolve('옛 값')
    await firstRun

    expect(signals[0].aborted).toBe(true)
    expect(widget.data.value).toBe('새 값')
    expect(widget.isLoading.value).toBe(false)
    scope.stop()
  })
})

describe('loadUpcomingScraps', () => {
  const now = new Date(2026, 11, 15, 10)
  const past = (n) => ({ id: n, deadlineAt: '2026-12-01T09:00:00', isClosed: true })
  const soon = (n, day) => ({ id: n, deadlineAt: `2026-12-${day}T09:00:00`, isClosed: false })
  const always = (n) => ({ id: n, deadlineAt: null, isAlwaysOpen: true })

  function pager(pages) {
    const calls = []
    const fetchPage = async (page) => {
      calls.push(page)
      return { results: pages[page - 1] ?? [], next: page < pages.length ? 'next' : null }
    }
    return { calls, fetchPage }
  }

  it('첫 페이지가 지난 공고로 차 있어도 다음 페이지에서 마감 임박을 찾는다', async () => {
    const { calls, fetchPage } = pager([
      [past(1), past(2)],
      [soon(3, 16), soon(4, 17)],
    ])

    const jobs = await loadUpcomingScraps(fetchPage, { now, limit: 5 })

    expect(jobs.map((job) => job.id)).toEqual([3, 4])
    expect(calls).toEqual([1, 2])
  })

  it('limit개를 찾으면 더 받지 않는다', async () => {
    const { calls, fetchPage } = pager([[soon(1, 16), soon(2, 17)], [soon(3, 18)]])

    const jobs = await loadUpcomingScraps(fetchPage, { now, limit: 2 })

    expect(jobs.map((job) => job.id)).toEqual([1, 2])
    expect(calls).toEqual([1])
  })

  it('상시 · 마감일 없는 공고가 나오면 멈춘다', async () => {
    const { calls, fetchPage } = pager([[soon(1, 16), always(2)], [soon(3, 18)]])

    await loadUpcomingScraps(fetchPage, { now, limit: 5 })

    expect(calls).toEqual([1])
  })

  it('최대 페이지까지만 받는다', async () => {
    const { calls, fetchPage } = pager(Array.from({ length: 20 }, (_, n) => [past(n)]))

    expect(await loadUpcomingScraps(fetchPage, { now, maxPages: 3 })).toEqual([])
    expect(calls).toEqual([1, 2, 3])
  })
})

describe('wikiEditMessage', () => {
  const edit = (overrides) => ({
    document: { id: 1, title: '유수정' },
    heading: '어록',
    editor: { id: 2, name: '이유진' },
    isNew: false,
    byOwner: false,
    ...overrides,
  })

  it('남의 위키 섹션을 추가 · 수정한 소식', () => {
    expect(wikiEditMessage(edit({ isNew: true }))).toBe(
      '이유진 님이 유수정 위키에 "어록" 섹션을 추가했어요',
    )
    expect(wikiEditMessage(edit())).toBe('이유진 님이 유수정 위키의 "어록" 섹션을 수정했어요')
  })

  it('주인이 고치면 자기 위키, 탈퇴한 사람이면 탈퇴한 사용자', () => {
    expect(wikiEditMessage(edit({ byOwner: true, editor: { id: 1, name: '유수정' } }))).toBe(
      '유수정 님이 자기 위키의 "어록" 섹션을 수정했어요',
    )
    expect(wikiEditMessage(edit({ editor: null }))).toBe(
      '탈퇴한 사용자가 유수정 위키의 "어록" 섹션을 수정했어요',
    )
  })
})
