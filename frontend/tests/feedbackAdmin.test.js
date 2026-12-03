import { beforeEach, describe, expect, it, vi } from 'vitest'

import { fetchFeedbackScreenshot, updateFeedback } from '@/api/admin'
import client from '@/api/client'
import { useFeedbackAdmin } from '@/composables/useFeedbackAdmin'
import {
  categoryLabel,
  changedFields,
  splitContent,
  STATUS_TABS,
  statusLabel,
} from '@/utils/feedbackAdmin'

const URL = '/admin/feedback/'
const list = (...ids) => ({ results: ids.map((id) => ({ id })), count: ids.length })
const failure = (status) => Object.assign(new Error(`${status}`), { status })

describe('이름 · 내용 나누기', () => {
  it('탭은 새로 옴부터 시작하고 마지막이 전체다', () => {
    expect(STATUS_TABS.map((tab) => tab.value)).toEqual(['new', 'checked', 'done', null])
  })

  it('유형 · 상태 이름을 보여 주고 모르는 값은 그대로 둔다', () => {
    expect(categoryLabel('inconvenience')).toBe('불편')
    expect(statusLabel('done')).toBe('반영함')
    expect(statusLabel('archived')).toBe('archived')
  })

  it('자동으로 붙은 환경 정보를 본문과 나눈다', () => {
    const content = '버튼이 안 눌려요.\n\n---\n상황: 500 에러 화면\n브라우저: Test/1.0'

    expect(splitContent(content)).toEqual({
      body: '버튼이 안 눌려요.',
      environment: '상황: 500 에러 화면\n브라우저: Test/1.0',
    })
  })

  it('환경 정보가 없으면 전부 본문이다', () => {
    expect(splitContent('제안이에요.')).toEqual({ body: '제안이에요.', environment: '' })
  })

  it('본문에 쓴 구분선은 남기고 마지막 것만 나눈다', () => {
    const content = '위\n\n---\n아래\n\n---\n브라우저: Test/1.0'

    expect(splitContent(content).body).toBe('위\n\n---\n아래')
  })
})

describe('바뀐 값 고르기', () => {
  const feedback = { status: 'new', adminMemo: '' }

  it('바뀐 것만 보낸다', () => {
    expect(changedFields(feedback, { status: 'done', adminMemo: '' })).toEqual({ status: 'done' })
    expect(changedFields(feedback, { status: 'new', adminMemo: ' 확인 ' })).toEqual({
      adminMemo: '확인',
    })
  })

  it('바뀐 것이 없으면 null이다', () => {
    expect(changedFields(feedback, { status: 'new', adminMemo: '   ' })).toBeNull()
  })

  it('메모를 지우는 것도 바뀐 것이다', () => {
    const memo = { status: 'checked', adminMemo: '원인 확인 중' }

    expect(changedFields(memo, { status: 'checked', adminMemo: '' })).toEqual({ adminMemo: '' })
  })
})

describe('API', () => {
  beforeEach(() => {
    vi.restoreAllMocks()
  })

  it('보낸 값만 PATCH한다', async () => {
    const patch = vi.spyOn(client, 'patch').mockResolvedValue({})

    await updateFeedback(3, { status: 'done' })

    expect(patch).toHaveBeenCalledExactlyOnceWith(`${URL}3/`, {
      status: 'done',
      adminMemo: undefined,
    })
  })

  it('스크린샷은 Blob으로 받는다', async () => {
    const get = vi.spyOn(client, 'get').mockResolvedValue(new Blob())
    const { signal } = new AbortController()

    await fetchFeedbackScreenshot(3, { signal })

    expect(get).toHaveBeenCalledExactlyOnceWith(`${URL}3/screenshot/`, {
      responseType: 'blob',
      signal,
    })
  })
})

describe('목록', () => {
  let get
  let patch
  let feedbacks

  const lastParams = () => get.mock.lastCall[1].params

  beforeEach(() => {
    vi.restoreAllMocks()
    get = vi.spyOn(client, 'get').mockResolvedValue(list(1, 2))
    patch = vi.spyOn(client, 'patch').mockResolvedValue({})
    feedbacks = useFeedbackAdmin()
  })

  it('처음에는 모든 반의 새로 온 피드백 첫 페이지를 불러온다', async () => {
    const loading = feedbacks.load()

    expect(feedbacks.isLoading.value).toBe(true)

    await loading

    expect(get).toHaveBeenCalledExactlyOnceWith(URL, {
      params: { status: 'new', classId: undefined, page: 1 },
    })
    expect(feedbacks.items.value.map((item) => item.id)).toEqual([1, 2])
    expect(feedbacks.count.value).toBe(2)
    expect(feedbacks.isLoading.value).toBe(false)
  })

  it('상태 · 반을 바꾸면 첫 페이지부터 보여 준다', async () => {
    await feedbacks.goToPage(3)
    await feedbacks.selectStatus(null)

    expect(lastParams()).toEqual({ status: undefined, classId: undefined, page: 1 })

    await feedbacks.goToPage(2)
    await feedbacks.selectClass(7)

    expect(lastParams()).toEqual({ status: undefined, classId: 7, page: 1 })
  })

  it('늦게 온 이전 응답으로 덮어쓰지 않는다', async () => {
    let resolveFirst

    get.mockReturnValueOnce(new Promise((resolve) => (resolveFirst = resolve)))

    const first = feedbacks.load()

    await feedbacks.selectStatus('done')
    resolveFirst(list(9))
    await first

    expect(feedbacks.items.value.map((item) => item.id)).toEqual([1, 2])
  })

  it('없어진 페이지면 첫 페이지로 돌아간다', async () => {
    get.mockRejectedValueOnce(failure(404))

    await feedbacks.goToPage(4)

    expect(feedbacks.page.value).toBe(1)
    expect(lastParams().page).toBe(1)
    expect(feedbacks.error.value).toBeNull()
  })

  it('불러오지 못하면 비우고 에러를 남긴다', async () => {
    get.mockRejectedValueOnce(failure(500))

    await feedbacks.load()

    expect(feedbacks.items.value).toEqual([])
    expect(feedbacks.error.value.status).toBe(500)
  })

  it('바꾼 뒤 목록을 다시 불러온다', async () => {
    await feedbacks.update(1, { status: 'done' })

    expect(patch).toHaveBeenCalledExactlyOnceWith(`${URL}1/`, {
      status: 'done',
      adminMemo: undefined,
    })
    expect(get).toHaveBeenCalledOnce()
  })

  it('그사이 지워졌으면 목록을 새로 고치고 에러를 넘긴다', async () => {
    patch.mockRejectedValueOnce(failure(404))

    await expect(feedbacks.update(1, { status: 'done' })).rejects.toMatchObject({ status: 404 })
    expect(get).toHaveBeenCalledOnce()
  })

  it('그 밖의 실패는 목록을 그대로 두고 에러를 넘긴다', async () => {
    patch.mockRejectedValueOnce(failure(400))

    await expect(feedbacks.update(1, { adminMemo: 'x' })).rejects.toMatchObject({ status: 400 })
    expect(get).not.toHaveBeenCalled()
  })
})
