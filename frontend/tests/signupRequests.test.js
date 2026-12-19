import { beforeEach, describe, expect, it, vi } from 'vitest'

import client from '@/api/client'
import { useSignupRequests } from '@/composables/useSignupRequests'

const URL = '/admin/signup-requests/'
const list = (...ids) => ({ results: ids.map((id) => ({ id })), count: ids.length })
const failure = (status) => Object.assign(new Error(`${status}`), { status })

let get
let post
let requests

const ids = () => requests.items.value.map((item) => item.id)
const lastParams = () => get.mock.lastCall[1].params

beforeEach(() => {
  vi.restoreAllMocks()
  get = vi.spyOn(client, 'get').mockResolvedValue(list(1, 2))
  post = vi.spyOn(client, 'post').mockResolvedValue({})
  requests = useSignupRequests()
})

describe('목록', () => {
  it('모든 반의 첫 페이지를 불러온다', async () => {
    const loading = requests.load()

    expect(requests.isLoading.value).toBe(true)

    await loading

    expect(get).toHaveBeenCalledExactlyOnceWith(URL, { params: { classId: undefined, page: 1 } })
    expect(ids()).toEqual([1, 2])
    expect(requests.count.value).toBe(2)
    expect(requests.isLoading.value).toBe(false)
  })

  it('반을 고르면 첫 페이지부터 보여준다', async () => {
    await requests.goToPage(3)
    await requests.selectClass(7)

    expect(lastParams()).toEqual({ classId: 7, page: 1 })
  })

  it('전체 반으로 되돌린다', async () => {
    await requests.selectClass(7)
    await requests.selectClass(null)

    expect(lastParams()).toEqual({ classId: undefined, page: 1 })
  })

  it('늦게 온 이전 결과와 오류로 덮어쓰지 않는다', async () => {
    const old = Promise.withResolvers()
    const oldError = Promise.withResolvers()

    get.mockReturnValueOnce(old.promise).mockReturnValueOnce(oldError.promise)
    get.mockResolvedValueOnce(list(9))

    const first = requests.load()
    const second = requests.selectClass(1)

    await requests.selectClass(2)
    old.resolve(list(1))
    oldError.reject(failure(500))
    await Promise.all([first, second])

    expect(ids()).toEqual([9])
    expect(requests.error.value).toBeNull()
  })

  it('이전 요청이 끝나도 새 요청을 기다리는 중이면 불러오는 중이다', async () => {
    const latest = Promise.withResolvers()
    const first = requests.load()

    get.mockReturnValueOnce(latest.promise)

    const second = requests.selectClass(2)

    await first

    expect(requests.isLoading.value).toBe(true)

    latest.resolve(list())
    await second

    expect(requests.isLoading.value).toBe(false)
  })

  it('실패하면 이전 목록을 지우고 오류를 남기며, 다시 시도하면 회복한다', async () => {
    await requests.load()
    get.mockRejectedValueOnce(failure(500))
    await requests.load()

    expect(ids()).toEqual([])
    expect(requests.count.value).toBe(0)
    expect(requests.error.value.status).toBe(500)

    await requests.load()

    expect(requests.error.value).toBeNull()
    expect(ids()).toEqual([1, 2])
  })

  it('없어진 페이지면 첫 페이지로 간다', async () => {
    get.mockRejectedValueOnce(failure(404))
    await requests.goToPage(2)

    expect(requests.page.value).toBe(1)
    expect(requests.error.value).toBeNull()
    expect(ids()).toEqual([1, 2])
  })

  it('첫 페이지의 404는 되풀이하지 않고 오류로 남긴다', async () => {
    get.mockRejectedValue(failure(404))
    await requests.load()

    expect(get).toHaveBeenCalledOnce()
    expect(requests.error.value.status).toBe(404)
  })
})

describe('승인 · 거절', () => {
  it('승인하고 목록을 다시 불러온다', async () => {
    await requests.approve(5)

    expect(post).toHaveBeenCalledExactlyOnceWith(`${URL}5/decision/`, { decision: 'approve' })
    expect(get).toHaveBeenCalledOnce()
  })

  it('사유와 함께 거절하고 목록을 다시 불러온다', async () => {
    await requests.reject(5, '반이 달라요')

    expect(post).toHaveBeenCalledExactlyOnceWith(`${URL}5/decision/`, {
      decision: 'reject',
      rejectedReason: '반이 달라요',
    })
    expect(get).toHaveBeenCalledOnce()
  })

  it.each([404, 409])('%s면 목록을 다시 불러오고 알린다', async (status) => {
    post.mockRejectedValueOnce(failure(status))

    await expect(requests.approve(5)).rejects.toMatchObject({ status })
    expect(get).toHaveBeenCalledOnce()
  })

  it.each([400, 403, 500])('%s면 목록을 그대로 두고 알린다', async (status) => {
    post.mockRejectedValueOnce(failure(status))

    await expect(requests.reject(5, 'x')).rejects.toMatchObject({ status })
    expect(get).not.toHaveBeenCalled()
  })

  it('처리는 됐지만 목록을 못 불러오면 처리 실패로 알리지 않는다', async () => {
    get.mockRejectedValueOnce(failure(500))
    await requests.approve(5)

    expect(requests.error.value.status).toBe(500)
  })
})
