import { createPinia } from 'pinia'
import { createApp } from 'vue'

import { setAuthHandlers } from '@/api/client'
import App from '@/App.vue'
import '@/assets/styles/tokens.css'
import '@/assets/styles/base.css'
import installPrimeVue from '@/plugins/primevue'
import router from '@/router'
import { useAuthStore } from '@/stores/auth'
import { isPageBreaking, showPageError } from '@/utils/pageError'

/** 앱을 만들고, 로그인 상태를 복구한 뒤 화면에 붙인다. */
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
      auth.clear()

      // 로그인 화면은 로그인 기능에서 'login' 이름으로 등록한다.
      if (router.hasRoute('login')) {
        router.push({ name: 'login' })
      }
    },
  })

  // 라우터가 첫 화면을 정하기 전에 복구해야 새로고침해도 로그인이 유지된다.
  await auth.restore()

  app.use(router)
  app.mount('#app')
}

bootstrap()
