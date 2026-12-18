import { onBeforeUnmount, onMounted, ref, shallowRef } from 'vue'

/**
 * 위젯 하나의 데이터. 위젯마다 따로 불러와서 하나가 실패해도 다른 위젯은 그대로 보인다.
 * load(signal)은 데이터를 돌려주는 함수. 다시 부르면 앞 요청은 취소한다.
 */
export function useWidgetData(load, { immediate = true } = {}) {
  const data = shallowRef(null)
  const isLoading = ref(false)
  const error = ref('')
  let controller = null

  async function reload() {
    controller?.abort()
    controller = new AbortController()
    const { signal } = controller

    isLoading.value = true
    error.value = ''

    try {
      const result = await load(signal)
      if (!signal.aborted) {
        data.value = result
      }
    } catch (failure) {
      if (!signal.aborted) {
        error.value = failure?.message || '불러오지 못했어요.'
      }
    } finally {
      if (!signal.aborted) {
        isLoading.value = false
      }
    }
  }

  if (immediate) {
    onMounted(reload)
  }
  onBeforeUnmount(() => controller?.abort())

  return { data, isLoading, error, reload }
}
