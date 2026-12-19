import { afterEach, describe, expect, it } from 'vitest'

import {
  clearPageError,
  ERROR_KIND,
  isPageBreaking,
  pageError,
  showPageError,
  toErrorKind,
} from '@/utils/pageError'

describe('에러 화면 종류', () => {
  it.each([
    [{ code: 'NETWORK_ERROR', status: null }, true, ERROR_KIND.NETWORK],
    [{ status: 404 }, false, ERROR_KIND.NETWORK],
    [{ code: 'NOT_FOUND', status: 404 }, true, ERROR_KIND.NOT_FOUND],
    [{ status: 500 }, true, ERROR_KIND.SERVER],
    [new TypeError('코드 오류'), true, ERROR_KIND.SERVER],
    [undefined, true, ERROR_KIND.SERVER],
  ])('%o, 온라인 %s → %s', (error, isOnline, expected) => {
    expect(toErrorKind(error, isOnline)).toBe(expected)
  })
})

describe('화면이 깨진 오류 판단', () => {
  const url = (code) => `https://vuejs.org/error-reference/#runtime-${code}`

  it.each([
    'setup function',
    'render function',
    'async component loader',
    'component update',
    url(0),
    url(1),
    url(13),
    url(14),
    url(15),
  ])('에러 화면을 보여준다: %s', (info) => {
    expect(isPageBreaking(info)).toBe(true)
  })

  it.each([
    'native event handler',
    'component event handler',
    'watcher callback',
    'mounted hook',
    undefined,
    url(3),
    url(5),
    url(6),
    url('m'),
  ])('화면을 그대로 둔다: %s', (info) => {
    expect(isPageBreaking(info)).toBe(false)
  })
})

describe('에러 화면 상태', () => {
  afterEach(clearPageError)

  it('오류 종류와 다시 시도할 주소를 담고, 닫으면 비운다', () => {
    showPageError({ status: 404 }, { retryPath: '/wiki' })
    expect(pageError.value).toEqual({ kind: ERROR_KIND.NOT_FOUND, retryPath: '/wiki' })

    clearPageError()
    expect(pageError.value).toBe(null)
  })
})
