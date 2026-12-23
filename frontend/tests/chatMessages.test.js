import { effectScope, ref } from 'vue'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import client from '@/api/client'
import { useChatMessages } from '@/composables/useChatMessages'

const message = (id) => ({ id, roomId: 7, content: `메시지 ${id}` })
// 서버는 최근순으로 준다
const page = (ids, next = null) => ({ results: ids.map(message), next })
const failure = (code, text = '실패했어요.') => Object.assign(new Error(text), { code })
const ids = (chat) => chat.messages.value.map((item) => item.id)

let get
let scope
let roomId
let chat

beforeEach(() => {
  vi.restoreAllMocks()
  get = vi.spyOn(client, 'get')
  roomId = ref(7)
  scope = effectScope()
  chat = scope.run(() => useChatMessages(roomId))
})

it('이모티콘 변경은 그 메시지에만 반영하고, 없는 메시지면 넘어간다', async () => {
  get.mockResolvedValue(page([2, 1]))
  await chat.loadLatest()

  chat.react({ messageId: 2, emoji: '👍', userId: 5, added: true })
  chat.react({ messageId: 99, emoji: '👍', userId: 5, added: true })

  expect(chat.messages.value.map((item) => item.reactions)).toEqual([
    undefined,
    [{ emoji: '👍', userIds: [5] }],
  ])
})

describe('최근 메시지', () => {
  it('오래된 것부터 쌓고 다음 cursor를 기억한다', async () => {
    get.mockResolvedValue(page([3, 2, 1], '/api/v1/chat-rooms/7/messages/?cursor=abc'))

    expect(await chat.loadLatest()).toBe(true)

    expect(ids(chat)).toEqual([1, 2, 3])
    expect(chat.nextCursor.value).toBe('abc')
    expect(chat.isLoading.value).toBe(false)
  })

  it('다시 연결한 뒤 채우기는 이전 메시지를 지우지 않고 cursor도 그대로 둔다', async () => {
    get.mockResolvedValueOnce(page([2, 1], '/x/?cursor=abc'))
    await chat.loadLatest()
    get.mockResolvedValueOnce(page([4, 3, 2]))

    await chat.loadLatest({ keepOlder: true })

    expect(ids(chat)).toEqual([1, 2, 3, 4])
    expect(chat.nextCursor.value).toBe('abc')
  })

  it('처음 불러오기 실패는 loadError, 채우기 실패는 화면을 가리지 않는다', async () => {
    get.mockRejectedValueOnce(failure('NETWORK_ERROR'))
    await chat.loadLatest()
    expect(chat.loadError.value.code).toBe('NETWORK_ERROR')

    get.mockResolvedValueOnce(page([1]))
    await chat.loadLatest()
    get.mockRejectedValueOnce(failure('NETWORK_ERROR'))
    await chat.loadLatest({ keepOlder: true })

    expect(chat.loadError.value).toBeNull()
    expect(ids(chat)).toEqual([1])
  })

  it('늦게 온 앞 요청의 응답은 버린다', async () => {
    let resolveFirst
    get.mockReturnValueOnce(new Promise((resolve) => (resolveFirst = resolve)))
    const first = chat.loadLatest()
    get.mockResolvedValueOnce(page([9]))
    await chat.loadLatest()

    resolveFirst(page([1]))

    expect(await first).toBe(false)
    expect(ids(chat)).toEqual([9])
  })
})

describe('이전 메시지', () => {
  beforeEach(async () => {
    get.mockResolvedValueOnce(page([5, 4], '/x/?cursor=abc'))
    await chat.loadLatest()
  })

  it('cursor로 불러와 위에 붙인다', async () => {
    get.mockResolvedValueOnce(page([3, 2]))

    expect(await chat.loadOlder()).toBe(true)

    expect(get.mock.lastCall[1].params).toEqual({ cursor: 'abc' })
    expect(ids(chat)).toEqual([2, 3, 4, 5])
    expect(chat.nextCursor.value).toBeNull()
    expect(await chat.loadOlder()).toBe(false)
  })

  it('실패하면 olderError에만 남긴다', async () => {
    get.mockRejectedValueOnce(failure('NETWORK_ERROR', '서버에 연결할 수 없어요.'))

    expect(await chat.loadOlder()).toBe(false)

    expect(chat.olderError.value).toBe('서버에 연결할 수 없어요.')
    expect(chat.loadError.value).toBeNull()
    expect(ids(chat)).toEqual([4, 5])
  })

  it('방을 바꾸면 앞 방의 응답은 버린다', async () => {
    let resolveOlder
    get.mockReturnValueOnce(new Promise((resolve) => (resolveOlder = resolve)))
    const older = chat.loadOlder()

    chat.reset()
    resolveOlder(page([3]))

    expect(await older).toBe(false)
    expect(ids(chat)).toEqual([])
  })
})

describe('새 메시지', () => {
  it('같은 메시지가 두 번 와도 한 번만 남는다', () => {
    chat.add(message(1))
    chat.add(message(1))

    expect(ids(chat)).toEqual([1])
  })
})

it('scope가 끝나면 진행 중인 요청을 취소한다', async () => {
  get.mockImplementationOnce(
    (url, { signal }) =>
      new Promise((resolve, reject) =>
        signal.addEventListener('abort', () => reject(failure('REQUEST_CANCELED'))),
      ),
  )
  const loading = chat.loadLatest()

  scope.stop()

  expect(await loading).toBe(false)
  expect(chat.loadError.value).toBeNull()
})
