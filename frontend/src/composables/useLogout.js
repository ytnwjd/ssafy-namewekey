import { useToast } from 'primevue/usetoast'
import { ref } from 'vue'
import { useRouter } from 'vue-router'

import { useAuthStore } from '@/stores/auth'

/** 로그아웃하고 로그인 화면으로 간다. 실패하면 로그인 상태를 유지하고 알린다. */
export function useLogout() {
  const auth = useAuthStore()
  const router = useRouter()
  const toast = useToast()
  const isLoggingOut = ref(false)

  async function logout() {
    if (isLoggingOut.value) {
      return
    }

    isLoggingOut.value = true

    try {
      await auth.logout()
      await router.push({ name: 'login' })
    } catch (error) {
      console.error(error)

      toast.add({
        severity: 'error',
        summary: '로그아웃하지 못했어요.',
        detail: error.message,
        life: 5000,
      })
    } finally {
      isLoggingOut.value = false
    }
  }

  return { isLoggingOut, logout }
}
