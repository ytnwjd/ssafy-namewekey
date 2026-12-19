import { describe, expect, it } from 'vitest'
import { createSSRApp, h } from 'vue'
import { createMemoryHistory, createRouter } from 'vue-router'
import { renderToString } from 'vue/server-renderer'

import MyInterestCompanies from '@/components/mypage/MyInterestCompanies.vue'
import installPrimeVue from '@/plugins/primevue'
import {
  idsWith,
  idsWithout,
  interestFailureMessage,
  MAX_INTEREST_COMPANIES,
  toCandidates,
} from '@/utils/interestCompanies'

const naver = { id: 1, name: '네이버', industry: '인터넷 포털 · 플랫폼' }
const kakao = { id: 2, name: '카카오', industry: '' }
const toss = { id: 3, name: '토스', industry: '핀테크' }

const many = (count) =>
  Array.from({ length: count }, (_, index) => ({ id: index + 1, name: `기업${index + 1}` }))

describe('toCandidates', () => {
  it('이미 담은 기업은 빼고 id · 이름 · 업종만 남긴다', () => {
    const results = [
      { ...naver, aliases: ['NAVER'], wikiEditCount: 3 },
      { ...toss, aliases: [] },
    ]

    expect(toCandidates(results, [naver])).toEqual([toss])
  })

  it('업종이 없으면 빈 문자열', () => {
    expect(toCandidates([{ id: 2, name: '카카오', industry: null }], [])).toEqual([kakao])
  })
})

describe('idsWith', () => {
  it('끝에 붙인다', () => {
    expect(idsWith([naver, kakao], toss)).toEqual([1, 2, 3])
  })

  it('이미 담은 기업이면 null', () => {
    expect(idsWith([naver], naver)).toBeNull()
  })

  it(`${MAX_INTEREST_COMPANIES}개가 차면 null`, () => {
    const full = many(MAX_INTEREST_COMPANIES)

    expect(idsWith(full, { id: 999, name: '하나 더' })).toBeNull()
    expect(idsWith(full.slice(1), { id: 999, name: '하나 더' })).toHaveLength(
      MAX_INTEREST_COMPANIES,
    )
  })
})

describe('idsWithout', () => {
  it('그 기업만 빼고 순서는 그대로', () => {
    expect(idsWithout([naver, kakao, toss], kakao)).toEqual([1, 3])
  })
})

describe('interestFailureMessage', () => {
  it('칸 오류가 있으면 그 문구', () => {
    const error = {
      message: '입력값을 확인해 주세요.',
      details: { companyIds: ['선택할 수 없는 기업이 있어요.'] },
    }

    expect(interestFailureMessage(error)).toBe('선택할 수 없는 기업이 있어요.')
  })

  it('칸 오류가 없으면 전체 문구', () => {
    expect(interestFailureMessage({ message: '네트워크 오류' })).toBe('네트워크 오류')
  })
})

const render = (props) => {
  const app = createSSRApp({ render: () => h(MyInterestCompanies, props) })

  installPrimeVue(app)
  app.use(
    createRouter({
      history: createMemoryHistory(),
      routes: [
        { path: '/companies', name: 'companies', component: { render: () => null } },
        { path: '/companies/:id', name: 'company-detail', component: { render: () => null } },
      ],
    }),
  )

  return renderToString(app)
}

describe('MyInterestCompanies', () => {
  it('담은 기업을 순서대로 보여 주고 기업 위키로 연결한다', async () => {
    const html = await render({ companies: [toss, naver] })

    expect(html.indexOf('토스')).toBeLessThan(html.indexOf('네이버'))
    expect(html).toContain('href="/companies/3"')
    expect(html).toContain('핀테크')
    expect(html).toContain('aria-label="네이버 빼기"')
  })

  it('비어 있으면 안내 문구', async () => {
    const html = await render({ companies: [] })

    expect(html).toContain('아직 담은 기업이 없어요.')
    expect(html).toContain('href="/companies"')
  })

  it('가득 차면 검색을 막는다', async () => {
    const html = await render({ companies: many(MAX_INTEREST_COMPANIES) })
    const input = html.match(/<input[^>]*id="my-interest-company"[^>]*>/)[0]

    expect(input).toContain('disabled')
    expect(input).toContain(`최대 ${MAX_INTEREST_COMPANIES}개까지 담았어요`)
  })
})
