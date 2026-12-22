import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { h } from 'vue'
import { createMemoryHistory, createRouter, RouterView } from 'vue-router'

import { fetchWikiDocument, updateWikiSection } from '@/api/wiki'
import { sectionEditLocation } from '@/utils/wikiEdit'
import WikiSectionEditView from '@/views/wiki/WikiSectionEditView.vue'

import { findAll, mountPage, textOf } from '../helpers/mountPage'

const mocks = vi.hoisted(() => ({
  toast: vi.fn(),
  auth: { isLoggedIn: true, user: { id: 1 } },
}))

vi.mock('@/api/wiki', () => ({ fetchWikiDocument: vi.fn(), updateWikiSection: vi.fn() }))
vi.mock('@/stores/auth', () => ({ useAuthStore: () => mocks.auth }))
vi.mock('primevue/usetoast', () => ({ useToast: () => ({ add: mocks.toast }) }))
vi.mock('primevue/button', async () => {
  const { h } = await import('vue')
  return {
    default: {
      props: ['label', 'loading', 'disabled'],
      setup: (props) => () =>
        h('button', { loading: props.loading, disabled: props.disabled }, props.label),
    },
  }
})
vi.mock('primevue/inputtext', () => ({
  default: { props: ['modelValue'], render: () => null },
}))
vi.mock('primevue/select', () => ({ default: { props: ['modelValue'], render: () => null } }))
vi.mock('md-editor-v3/lib/style.css', () => ({}))
vi.mock('md-editor-v3', async () => {
  const { h } = await import('vue')
  return {
    MdPreview: { render: () => null },
    MdEditor: {
      props: ['modelValue'],
      emits: ['update:modelValue'],
      setup: (props, { emit }) => {
        return () =>
          h('textarea', {
            value: props.modelValue,
            onInput: (text) => emit('update:modelValue', text),
          })
      },
    },
  }
})

const section = (id, heading) => ({
  id,
  heading,
  body: `${heading} 본문`,
  version: 1,
  editScope: 'owner',
  canEdit: true,
  isHidden: false,
  children: [],
})
const wiki = () => ({
  id: 3,
  title: '홍길동',
  docType: 'personal',
  owner: { id: 1 },
  sections: [section(7, '개요'), section(8, '취준 현황')],
})

function deferred() {
  let resolve
  let reject
  const promise = new Promise((res, rej) => {
    resolve = res
    reject = rej
  })
  return { promise, resolve, reject }
}

const flush = () => new Promise((resolve) => setTimeout(resolve))

describe('저장 응답이 늦을 때 섹션 편집 화면 이동', () => {
  let router
  let page
  let confirm

  const one = (match) => findAll(page.root, match)[0]
  const button = (label) => one((node) => node.tag === 'button' && textOf(node) === label)
  const editor = () => one((node) => node.tag === 'textarea')
  const path = () => router.currentRoute.value.fullPath
  const save = async () => {
    one((node) => node.tag === 'form').props.onSubmit({ preventDefault() {} })
    await flush()
  }
  const write = async (text) => {
    editor().props.onInput(text)
    await flush()
  }

  beforeEach(async () => {
    confirm = vi.fn(() => true)
    vi.stubGlobal('window', {
      confirm,
      addEventListener: vi.fn(),
      removeEventListener: vi.fn(),
    })
    vi.stubGlobal('document', { title: '' })
    mocks.auth.isLoggedIn = true
    mocks.toast.mockReset()
    fetchWikiDocument.mockReset().mockImplementation(async () => wiki())
    updateWikiSection.mockReset()

    const empty = { render: () => null }
    router = createRouter({
      history: createMemoryHistory(),
      routes: [
        { path: '/wiki', name: 'wiki', component: empty },
        { path: '/wiki/:id', name: 'wiki-document', component: empty },
        {
          path: '/wiki/:id/sections/:sectionId/edit',
          name: 'wiki-section-edit',
          component: WikiSectionEditView,
        },
        { path: '/login', name: 'login', component: empty },
      ],
    })
    await router.push(sectionEditLocation(3, 7))
    page = mountPage({ render: () => h(RouterView) }, (app) => app.use(router))
    await flush()
  })

  afterEach(() => {
    page.unmount()
    vi.unstubAllGlobals()
  })

  it.each([
    ['다른 섹션', sectionEditLocation(3, 8)],
    ['위키 문서', { name: 'wiki-document', params: { id: '3' } }],
    ['위키 목록', { name: 'wiki' }],
  ])('저장 중에는 %s(으)로 옮기지 않고, 응답이 오면 저장한 섹션으로 돌아간다', async (_, to) => {
    const response = deferred()
    updateWikiSection.mockReturnValue(response.promise)
    await write('고친 본문')
    await save()

    await router.push(to)
    await flush()

    expect(path()).toBe('/wiki/3/sections/7/edit')
    expect(editor().props.value).toBe('고친 본문')
    expect(button('저장').props.loading).toBe(true)
    expect(confirm).not.toHaveBeenCalled()
    expect(mocks.toast).toHaveBeenCalledExactlyOnceWith(
      expect.objectContaining({ severity: 'info' }),
    )

    response.resolve({ ...section(7, '개요'), body: '고친 본문', version: 2 })
    await flush()

    expect(path()).toBe('/wiki/3#section-7')
    expect(mocks.toast).toHaveBeenLastCalledWith(
      expect.objectContaining({ summary: '섹션을 저장했어요.' }),
    )
  })

  it('늦게 온 저장이 실패하면 쓰던 내용을 두고, 그 뒤에는 확인을 거쳐 옮길 수 있다', async () => {
    const response = deferred()
    updateWikiSection.mockReturnValue(response.promise)
    await write('고친 본문')
    await save()
    await router.push(sectionEditLocation(3, 8))

    response.reject({ code: 'NETWORK_ERROR', message: '서버에 연결할 수 없어요.' })
    await flush()

    expect(editor().props.value).toBe('고친 본문')
    expect(textOf(page.root)).toContain('서버에 연결할 수 없어요.')
    expect(button('저장').props.loading).toBe(false)

    await router.push(sectionEditLocation(3, 8))
    await flush()

    expect(confirm).toHaveBeenCalledOnce()
    expect(path()).toBe('/wiki/3/sections/8/edit')
    expect(editor().props.value).toBe('취준 현황 본문')
  })

  it('편집 충돌 안내 중에 다른 섹션으로 옮기면 저장 버튼 잠금이 풀린다', async () => {
    updateWikiSection.mockRejectedValue({
      code: 'WIKI_EDIT_CONFLICT',
      details: { section: { ...section(7, '개요'), version: 2 } },
    })
    await write('고친 본문')
    await save()
    expect(button('저장').props.disabled).toBe(true)

    await router.push(sectionEditLocation(3, 8))
    await flush()

    expect(path()).toBe('/wiki/3/sections/8/edit')
    expect(button('저장').props.disabled).toBe(false)
  })

  it.each([
    ['저장 중에', true],
    ['쓰던 중에', false],
  ])('%s 로그인이 풀리면 묻지 않고 로그인 화면으로 보낸다', async (_, isSaving) => {
    updateWikiSection.mockReturnValue(deferred().promise)
    await write('고친 본문')
    if (isSaving) {
      await save()
    }

    // 확인창이 뜨면 취소한 것으로 본다
    confirm.mockReturnValue(false)
    mocks.auth.isLoggedIn = false
    await router.push({ name: 'login' })

    expect(path()).toBe('/login')
    expect(confirm).not.toHaveBeenCalled()
    expect(mocks.toast).not.toHaveBeenCalled()
  })
})
