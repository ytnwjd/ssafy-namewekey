import { beforeEach, describe, expect, it, vi } from 'vitest'
import { reactive } from 'vue'

import * as api from '@/api/posts'
import { usePostLike } from '@/composables/usePostLike'

vi.mock('@/api/posts', () => ({
  likePost: vi.fn(),
  unlikePost: vi.fn(),
}))

function deferred() {
  let resolve
  let reject
  const promise = new Promise((res, rej) => {
    resolve = res
    reject = rej
  })
  return { promise, resolve, reject }
}

describe('usePostLike', () => {
  beforeEach(() => {
    vi.resetAllMocks()
  })

  it('누르면 바로 반영하고, 응답 개수로 맞춘다', async () => {
    const pending = deferred()
    api.likePost.mockReturnValue(pending.promise)
    const post = reactive({ id: 7, isLiked: false, likeCount: 2 })
    const { isLiking, toggleLike } = usePostLike()

    const done = toggleLike(post)
    expect(post).toMatchObject({ isLiked: true, likeCount: 3 })
    expect(isLiking.value).toBe(true)

    // 그사이 다른 사람도 눌러서 서버 개수는 4
    pending.resolve({ liked: true, likeCount: 4 })
    await done
    expect(api.likePost).toHaveBeenCalledWith(7)
    expect(post).toMatchObject({ isLiked: true, likeCount: 4 })
    expect(isLiking.value).toBe(false)
  })

  it('눌린 글은 취소 요청을 보낸다', async () => {
    api.unlikePost.mockResolvedValue({ liked: false, likeCount: 0 })
    const post = reactive({ id: 7, isLiked: true, likeCount: 1 })

    await usePostLike().toggleLike(post)

    expect(api.unlikePost).toHaveBeenCalledWith(7)
    expect(api.likePost).not.toHaveBeenCalled()
    expect(post).toMatchObject({ isLiked: false, likeCount: 0 })
  })

  it('응답 전에 다시 눌러도 요청은 하나만 간다', async () => {
    const pending = deferred()
    api.likePost.mockReturnValue(pending.promise)
    const post = reactive({ id: 7, isLiked: false, likeCount: 0 })
    const { toggleLike } = usePostLike()

    const first = toggleLike(post)
    await toggleLike(post)
    await toggleLike(post)
    pending.resolve({ liked: true, likeCount: 1 })
    await first

    expect(api.likePost).toHaveBeenCalledTimes(1)
    expect(api.unlikePost).not.toHaveBeenCalled()
    expect(post).toMatchObject({ isLiked: true, likeCount: 1 })
  })

  it('실패하면 원래대로 돌리고 알린다', async () => {
    const failure = new Error('글이 없거나 볼 수 없어요.')
    api.likePost.mockRejectedValue(failure)
    const onError = vi.fn()
    const post = reactive({ id: 7, isLiked: false, likeCount: 5 })
    const { isLiking, toggleLike } = usePostLike({ onError })

    await toggleLike(post)

    expect(post).toMatchObject({ isLiked: false, likeCount: 5 })
    expect(onError).toHaveBeenCalledWith(failure)
    expect(isLiking.value).toBe(false)
  })
})
