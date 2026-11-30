import { defineStore } from 'pinia'
import { computed, ref } from 'vue'

import { refreshAccessToken } from '@/api/client'

/** 로그인 상태. access 토큰은 메모리에만 두고 브라우저 저장소에 쓰지 않는다. */
export const useAuthStore = defineStore('auth', () => {
  const accessToken = ref(null)
  const user = ref(null)
  const isLoggedIn = computed(() => accessToken.value !== null)

  function setAccessToken(token) {
    accessToken.value = token
  }

  function setUser(value) {
    user.value = value
  }

  function clear() {
    accessToken.value = null
    user.value = null
  }

  /** 새로고침으로 사라진 access를 refresh 쿠키로 되찾는다. 실패하면 비로그인으로 시작한다. */
  async function restore() {
    try {
      await refreshAccessToken()

      return true
    } catch {
      return false
    }
  }

  return { accessToken, user, isLoggedIn, setAccessToken, setUser, clear, restore }
})
