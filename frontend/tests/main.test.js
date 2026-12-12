import { describe, expect, it } from 'vitest'
import { effectScope } from 'vue'

import { useWidgetData } from '@/composables/useWidgetData'
import {
  briefingSummary,
  dDayLabel,
  daysLeft,
  filterClassmates,
  primaryRoleName,
  upcomingDeadlines,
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
