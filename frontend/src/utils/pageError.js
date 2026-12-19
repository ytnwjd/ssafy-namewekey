import { shallowRef } from 'vue'

/** 에러 화면 종류. */
export const ERROR_KIND = {
  NOT_FOUND: 'notFound',
  SERVER: 'server',
  NETWORK: 'network',
}

// 화면을 그리지 못하게 만드는 오류. 운영 빌드에서는 이름 대신 번호가 온다.
const BREAKING_SOURCES = new Set([
  'setup function',
  'render function',
  'async component loader',
  'scheduler flush',
  'component update',
])

const BREAKING_CODES = new Set(['0', '1', '13', '14', '15'])

/** 지금 보여줄 에러 화면. 없으면 null. */
export const pageError = shallowRef(null)

/** 오류에 맞는 에러 화면 종류를 고른다. */
export function toErrorKind(error, isOnline = globalThis.navigator?.onLine ?? true) {
  if (!isOnline || error?.code === 'NETWORK_ERROR') {
    return ERROR_KIND.NETWORK
  }

  if (error?.status === 404) {
    return ERROR_KIND.NOT_FOUND
  }

  return ERROR_KIND.SERVER
}

/**
 * Vue errorHandler의 info로 화면이 깨진 오류인지 판단한다.
 * 버튼 클릭 같은 이벤트의 오류까지 에러 화면으로 바꾸면 입력하던 내용이 사라진다.
 */
export function isPageBreaking(info) {
  const code = /#runtime-(\w+)$/.exec(info)?.[1]

  return code ? BREAKING_CODES.has(code) : BREAKING_SOURCES.has(info)
}

/** 본문 대신 에러 화면을 보여준다. retryPath가 있으면 다시 시도할 때 그 주소로 간다. */
export function showPageError(error, { retryPath = null } = {}) {
  pageError.value = { kind: toErrorKind(error), retryPath }
}

/** 에러 화면을 닫는다. */
export function clearPageError() {
  pageError.value = null
}
