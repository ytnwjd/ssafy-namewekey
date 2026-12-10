import { defineStore } from 'pinia'
import { computed, ref } from 'vue'

import * as authApi from '@/api/auth'
import { refreshAccessToken } from '@/api/client'
import { announceLogin, announceLogout } from '@/utils/authSync'

/** 로그인 상태. access 토큰은 메모리에만 두고 브라우저 저장소에 쓰지 않는다. */
export const useAuthStore = defineStore('auth', () => {
  const accessToken = ref(null)
  const user = ref(null)
  // 로그인 여부를 확인했는지. 확인 전에는 비로그인으로 단정하지 않는다.
  const isReady = ref(false)
  // 쓰던 중에 로그인이 만료됐는지. 로그인 화면의 안내에 쓴다.
  const isExpired = ref(false)

  const isLoggedIn = computed(() => accessToken.value !== null && user.value !== null)
  const isApproved = computed(() => isLoggedIn.value && user.value.status === 'approved')
  const isRoot = computed(() => isApproved.value && user.value.role === 'root')
  const isAdmin = computed(() => isRoot.value || (isApproved.value && user.value.role === 'leader'))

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

  /** 로그인 만료. 동시에 여러 요청이 만료돼도 안내는 남긴다. */
  function expire() {
    if (isLoggedIn.value) {
      isExpired.value = true
    }

    clear()
  }

  async function login(credentials) {
    const result = await authApi.login(credentials)

    setAccessToken(result.access)
    setUser(result.user)
    isReady.value = true
    isExpired.value = false
    announceLogin(result.user.id)
  }

  /** 서버에서 refresh를 폐기한 뒤에만 로그인 상태를 지운다. */
  async function logout() {
    await authApi.logout()
    leave()
    announceLogout()
  }

  /** 로그아웃한 상태로 바꾼다. 다른 탭에서 로그아웃했을 때도 쓴다. */
  function leave() {
    clear()
    isExpired.value = false
  }

  /** 다른 탭에서 로그인한 사용자가 이 탭의 사용자와 다른지. */
  function isReplacedBy(userId) {
    return accessToken.value !== null && user.value?.id !== userId
  }

  /** 승인 상태를 다시 확인해 거절 사유를 돌려준다. */
  async function refreshStatus() {
    // 기다리는 동안 로그아웃하거나 다른 계정으로 바꾸면 이전 계정의 응답을 버린다.
    const userId = user.value?.id
    const isSameSession = () => accessToken.value !== null && user.value?.id === userId

    const { status, rejectedReason } = await authApi.fetchAuthStatus()

    if (!user.value || !isSameSession()) {
      return rejectedReason
    }

    setUser({ ...user.value, status })

    // 승인되면 서버가 개인 위키를 만들므로 내 정보를 다시 받아 위키 id를 채운다.
    if (status === 'approved') {
      const me = await authApi.fetchMe()

      if (isSameSession() && me.id === userId) {
        setUser(me)
      }
    }

    return rejectedReason
  }

  async function requestRestore() {
    try {
      await refreshAccessToken()

      const me = await authApi.fetchMe()

      // 기다리는 동안 다른 탭에서 로그아웃했으면 되살리지 않는다.
      if (accessToken.value) {
        setUser(me)
      }
    } catch (error) {
      // 서버 오류나 네트워크 문제는 비로그인이 아니므로 다음에 다시 확인한다.
      if (error.status !== 401) {
        throw error
      }

      clear()
    }

    isReady.value = true
  }

  let restoring = null

  /** 새로고침으로 사라진 로그인 상태를 refresh 쿠키로 되찾는다. 확인하지 못하면 에러를 던진다. */
  async function restore() {
    if (isReady.value) {
      return
    }

    restoring ??= requestRestore().finally(() => {
      restoring = null
    })

    await restoring
  }

  return {
    accessToken,
    user,
    isReady,
    isExpired,
    isLoggedIn,
    isApproved,
    isRoot,
    isAdmin,
    setAccessToken,
    setUser,
    clear,
    expire,
    login,
    logout,
    leave,
    isReplacedBy,
    refreshStatus,
    restore,
  }
})
