import { createPinia } from 'pinia'
import { createApp } from 'vue'

import { setAuthHandlers } from '@/api/client'
import App from '@/App.vue'
import '@/assets/styles/tokens.css'
import '@/assets/styles/base.css'
import installPrimeVue from '@/plugins/primevue'
import router from '@/router'
import { ACCESS, toLogin } from '@/router/guard'
import { useAuthStore } from '@/stores/auth'
import { listenAuth } from '@/utils/authSync'
import { isPageBreaking, showPageError } from '@/utils/pageError'

/** 앱을 만들고, 첫 화면이 정해지면 화면에 붙인다. */
async function bootstrap() {
  const app = createApp(App)

  app.use(createPinia())
  installPrimeVue(app)

  // 화면 코드의 오류로 흰 화면이 남지 않게 한다.
  app.config.errorHandler = (error, instance, info) => {
    console.error(error)

    if (isPageBreaking(info)) {
      showPageError(error)
    }
  }

  const auth = useAuthStore()

  setAuthHandlers({
    getAccessToken: () => auth.accessToken,
    onTokenRefreshed: auth.setAccessToken,
    onSessionExpired: () => {
      const { currentRoute } = router

      auth.expire()

      // 첫 화면을 정하는 중이면 라우터 가드가 보낸다.
      if (auth.isReady && !currentRoute.value.meta.access) {
        router.push(toLogin(currentRoute.value.fullPath))
      } else if (currentRoute.value.meta.access === ACCESS.UNAPPROVED) {
        router.push({ name: 'login' })
      }
    },
  })

  listenAuth({
    onLogin: (userId) => {
      // 이전 사용자의 화면과 데이터가 남지 않게 새로 시작한다.
      if (auth.isReplacedBy(userId)) {
        window.location.reload()
      }
    },
    onLogout: () => {
      const { access } = router.currentRoute.value.meta

      auth.leave()

      if (auth.isReady && (!access || access === ACCESS.UNAPPROVED)) {
        router.push({ name: 'login' })
      }
    },
  })

  // 뒤로 가기로 되살아난 화면은 그동안의 신호를 받지 못했다.
  window.addEventListener('pageshow', (event) => {
    if (event.persisted) {
      window.location.reload()
    }
  })

  app.use(router)

  // 로그인 확인이 끝나기 전에 빈 화면 틀이 보이지 않게 한다. 실패하면 라우터가 에러 화면을 띄운다.
  await router.isReady().catch(() => {})

  app.mount('#app')
}

bootstrap()
