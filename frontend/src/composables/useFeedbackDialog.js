import { readonly, shallowRef } from 'vue'

// 헤더 · 에러 화면 어디서 열어도 App.vue의 피드백 창 하나를 쓴다.
const request = shallowRef(null)

/** 피드백 창 열기 · 닫기. 열려 있으면 { category, context }, 닫혀 있으면 null. */
export function useFeedbackDialog() {
  function open({ category = 'bug', context = '' } = {}) {
    request.value = { category, context }
  }

  function close() {
    request.value = null
  }

  return { request: readonly(request), open, close }
}
