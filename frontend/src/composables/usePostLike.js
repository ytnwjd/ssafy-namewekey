import { ref } from 'vue'

import { likePost, unlikePost } from '@/api/posts'
import { toggledLike } from '@/utils/posts'

/**
 * 자료 좋아요 누르기 · 취소.
 * 누르는 즉시 화면에 반영하고, 응답이 오면 서버 개수로 맞춘다 (그사이 다른 사람이 누른 것까지).
 * 응답을 기다리는 동안은 다시 누를 수 없어서 연타해도 요청이 하나씩만 간다.
 * 실패하면 누르기 전 상태로 되돌리고 onError(failure)를 부른다.
 */
export function usePostLike({ onError } = {}) {
  const isLiking = ref(false)

  async function toggleLike(post) {
    if (isLiking.value || !post) {
      return
    }

    const before = { isLiked: post.isLiked, likeCount: post.likeCount }
    Object.assign(post, toggledLike(before))
    isLiking.value = true

    try {
      const result = await (before.isLiked ? unlikePost(post.id) : likePost(post.id))
      Object.assign(post, { isLiked: result.liked, likeCount: result.likeCount })
    } catch (failure) {
      Object.assign(post, before)
      onError?.(failure)
    } finally {
      isLiking.value = false
    }
  }

  return { isLiking, toggleLike }
}
