import { describe, expect, it } from 'vitest'
import { createSSRApp, h } from 'vue'
import { createMemoryHistory, createRouter } from 'vue-router'
import { renderToString } from 'vue/server-renderer'

import BaseBadge from '@/components/common/BaseBadge.vue'
import BaseCard from '@/components/common/BaseCard.vue'
import BaseTag from '@/components/common/BaseTag.vue'
import { BADGE_VARIANTS, tagText } from '@/utils/badge'
import { categoryBadge, statusBadge } from '@/utils/feedbackAdmin'

const render = (component, props = {}, slots = {}) => {
  const app = createSSRApp({ render: () => h(component, props, slots) })

  app.use(
    createRouter({
      history: createMemoryHistory(),
      routes: [{ path: '/:pathMatch(.*)*', component: { render: () => null } }],
    }),
  )

  return renderToString(app)
}

describe('태그 글자', () => {
  it('해시태그는 #을 한 번만 붙인다', () => {
    expect(tagText('Kafka', true)).toBe('#Kafka')
    expect(tagText('##Kafka', true)).toBe('#Kafka')
  })

  it('해시태그가 아니면 그대로, 빈 값은 빈 문자열', () => {
    expect(tagText(' Spring ')).toBe('Spring')
    expect(tagText(null)).toBe('')
  })
})

describe('피드백 배지 색', () => {
  it('버그와 새로 온 피드백만 색을 쓴다', () => {
    expect(categoryBadge('bug')).toBe('missing')
    expect(categoryBadge('idea')).toBe('neutral')
    expect(statusBadge('new')).toBe('green')
    expect(statusBadge('done')).toBe('neutral')
  })

  it('고르는 색은 모두 배지 종류에 있다', () => {
    const used = ['bug', 'idea'].map(categoryBadge).concat(['new', 'done'].map(statusBadge))

    expect(used.every((variant) => BADGE_VARIANTS.includes(variant))).toBe(true)
  })
})

describe('BaseBadge', () => {
  it('종류를 클래스로 붙이고 기본은 neutral', async () => {
    const hot = await render(BaseBadge, { variant: 'hot' }, { default: () => 'HOT' })
    const plain = await render(BaseBadge, {}, { default: () => '확인함' })

    expect(hot).toContain('is-hot')
    expect(hot).toContain('HOT')
    expect(plain).toContain('is-neutral')
  })
})

describe('BaseCard', () => {
  it('제목과 버튼 자리를 그린다', async () => {
    const html = await render(
      BaseCard,
      { as: 'article', title: '최근 위키 편집', titleTag: 'h2' },
      { actions: () => '더 보기', default: () => '본문' },
    )

    expect(html).toMatch(/^<article class="card"/)
    expect(html).toMatch(/<h2 class="title"[^>]*>.*최근 위키 편집.*<\/h2>/)
    expect(html).toContain('더 보기')
    expect(html).toContain('본문')
  })

  it('제목이 없으면 머리를 그리지 않고, 누를 수 있으면 표시한다', async () => {
    const html = await render(BaseCard, { interactive: true }, { default: () => '본문' })

    expect(html).not.toContain('<header')
    expect(html).toContain('is-interactive')
  })
})

describe('BaseTag', () => {
  it('지우기 버튼에 태그 이름을 붙인다', async () => {
    const html = await render(BaseTag, { label: 'Kafka', hash: true, removable: true })

    expect(html).toContain('#Kafka')
    expect(html).toContain('aria-label="#Kafka 지우기"')
  })

  it('to가 있으면 링크로, 없으면 글자로 그린다', async () => {
    const link = await render(BaseTag, { label: 'Spring', to: '/search?q=Spring', code: true })
    const text = await render(BaseTag, { label: 'Spring' })

    expect(link).toContain('href="/search?q=Spring"')
    expect(link).toContain('is-code')
    expect(text).not.toContain('href=')
    expect(text).not.toContain('<button')
  })
})
