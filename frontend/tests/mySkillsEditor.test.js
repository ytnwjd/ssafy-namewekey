import { describe, expect, it } from 'vitest'
import { createSSRApp, h } from 'vue'
import { createMemoryHistory, createRouter } from 'vue-router'
import { renderToString } from 'vue/server-renderer'

import MySkillsEditor from '@/components/mypage/MySkillsEditor.vue'
import installPrimeVue from '@/plugins/primevue'
import { MAX_SKILLS } from '@/utils/signupForm'

const render = (props) => {
  const app = createSSRApp({ render: () => h(MySkillsEditor, props) })

  installPrimeVue(app)
  app.use(
    createRouter({
      history: createMemoryHistory(),
      routes: [{ path: '/:pathMatch(.*)*', component: { render: () => null } }],
    }),
  )

  return renderToString(app)
}

const skill = (n, level = 1) => ({ slug: `skill-${n}`, name: `Skill ${n}`, level })

describe('보유 기술 편집', () => {
  it('기술마다 숙련도 선택과 빼기 버튼을 그린다', async () => {
    const html = await render({ skills: [skill(1, 2), skill(2)] })

    expect(html).toContain('Skill 1')
    expect(html).toContain('aria-label="Skill 1 숙련도"')
    expect(html).toContain('aria-label="Skill 2 빼기"')
    expect(html).not.toContain('아직 등록한 기술이 없어요.')
  })

  it('기술이 없으면 안내를 보여 준다', async () => {
    expect(await render({ skills: [] })).toContain('아직 등록한 기술이 없어요.')
  })

  it('한도까지 채우면 검색을 막는다', async () => {
    const full = Array.from({ length: MAX_SKILLS }, (_, n) => skill(n))
    const html = await render({ skills: full })

    expect(html).toContain(`최대 ${MAX_SKILLS}개까지 등록했어요`)
    const input = html.match(/<input[^>]*id="my-skill"[^>]*>/)[0]
    expect(input).toMatch(/\sdisabled[\s>]/)
  })

  it('내 위키가 있으면 링크를 건다', async () => {
    const html = await render({ skills: [], wikiTo: { path: '/wiki/3' } })

    expect(html).toMatch(/<a[^>]*href="\/wiki\/3"[^>]*>내 위키<\/a>/)
  })
})
