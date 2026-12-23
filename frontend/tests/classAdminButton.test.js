import { createPinia } from 'pinia'
import PrimeVue from 'primevue/config'
import ToastService from 'primevue/toastservice'
import { describe, expect, it } from 'vitest'
import { createSSRApp } from 'vue'
import { createMemoryHistory, createRouter } from 'vue-router'
import { renderToString } from 'vue/server-renderer'

import AppHeader from '@/components/layout/AppHeader.vue'
import ClassAdminButton from '@/components/main/ClassAdminButton.vue'
import { useAuthStore } from '@/stores/auth'

const page = { render: () => null }

function render(component, role) {
  const pinia = createPinia()
  const auth = useAuthStore(pinia)

  auth.setAccessToken('test')
  auth.setUser({ id: 1, name: '김싸피', role, status: 'approved' })

  const app = createSSRApp(component)

  app.use(pinia)
  app.use(PrimeVue)
  app.use(ToastService)
  app.use(
    createRouter({
      history: createMemoryHistory(),
      routes: [
        { path: '/admin/signup-requests', name: 'admin-signup-requests', component: page },
        { path: '/mypage', name: 'mypage', component: page },
        { path: '/:pathMatch(.*)*', component: page },
      ],
    }),
  )

  return renderToString(app)
}

describe('관리 화면으로 가는 길', () => {
  it('반장은 메인의 우리 반 WeKey 관리 버튼을 쓰고 헤더에는 관리자 링크가 없다', async () => {
    const button = await render(ClassAdminButton, 'leader')

    expect(button).toContain('우리 반 WeKey 관리')
    expect(button).toContain('href="/admin/signup-requests"')
    expect(await render(AppHeader, 'leader')).not.toContain('/admin/')
  })

  it('루트는 헤더의 관리자 링크만 쓴다', async () => {
    expect(await render(ClassAdminButton, 'root')).not.toContain('우리 반 WeKey 관리')
    expect(await render(AppHeader, 'root')).toContain('href="/admin/signup-requests"')
  })

  it('일반 구성원에게는 둘 다 없다', async () => {
    expect(await render(ClassAdminButton, 'member')).not.toContain('우리 반 WeKey 관리')
    expect(await render(AppHeader, 'member')).not.toContain('/admin/')
  })
})
