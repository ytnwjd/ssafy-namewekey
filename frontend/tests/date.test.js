import { describe, expect, it } from 'vitest'

import {
  formatDate,
  formatDateTime,
  formatLongDate,
  formatRelative,
  formatTime,
} from '@/utils/date'

describe('KST 날짜 표시', () => {
  it('UTC 시각을 KST로 바꾸고 날짜가 넘어간다', () => {
    expect(formatDateTime('2026-12-11T15:05:00Z')).toBe('2026.12.12 00:05')
  })

  it('날짜와 시각을 따로 표시한다', () => {
    expect(formatDate('2026-12-11T14:30:00+09:00')).toBe('2026.12.11')
    expect(formatTime('2026-12-11T14:30:00+09:00')).toBe('14:30')
    expect(formatDate('2026-12-11')).toBe('2026.12.11')
  })

  it('긴 날짜는 KST 기준으로 요일까지 쓴다', () => {
    expect(formatLongDate('2026-12-11T14:59:59Z')).toBe('2026년 12월 11일 금요일')
    expect(formatLongDate('2026-12-11T15:00:00Z')).toBe('2026년 12월 12일 토요일')
  })

  it.each([null, undefined, '', 'abc'])('값이 없거나 잘못되면 빈 문자열: %s', (value) => {
    for (const format of [formatDate, formatLongDate, formatTime, formatDateTime, formatRelative]) {
      expect(format(value)).toBe('')
    }
  })

  it.each([
    ['2026-12-11T12:00:30+09:00', '방금 전'], // 서버 시계가 조금 빠른 경우
    ['2026-12-11T11:59:01+09:00', '방금 전'],
    ['2026-12-11T11:59:00+09:00', '1분 전'],
    ['2026-12-11T11:00:00+09:00', '1시간 전'],
    ['2026-12-10T12:00:00+09:00', '1일 전'],
    ['2026-12-04T12:00:01+09:00', '6일 전'],
    ['2026-12-04T12:00:00+09:00', '2026.12.04'],
  ])('지난 시간: %s → %s', (value, expected) => {
    expect(formatRelative(value, '2026-12-11T12:00:00+09:00')).toBe(expected)
  })
})
