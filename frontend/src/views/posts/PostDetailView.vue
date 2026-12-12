<!-- 자료 상세. Markdown 본문 · 태그를 보여 주고, 좋아요를 누를 수 있다. 작성자는 고치기, 작성자 · 관리자는 지우기를 할 수 있다. -->
<script setup>
import { ArrowLeft, Eye, Heart } from '@lucide/vue'
import { MdPreview } from 'md-editor-v3'
import 'md-editor-v3/lib/preview.css'
import Button from 'primevue/button'
import Dialog from 'primevue/dialog'
import { useToast } from 'primevue/usetoast'
import { onBeforeUnmount, ref, watch } from 'vue'
import { RouterLink, useRoute, useRouter } from 'vue-router'

import { deletePost, fetchPost, likePost, unlikePost } from '@/api/posts'
import BaseBadge from '@/components/common/BaseBadge.vue'
import BaseTag from '@/components/common/BaseTag.vue'
import { formatDateTime } from '@/utils/date'
import { authorName, canLikePost, categoryLabel, toggledLike } from '@/utils/posts'

const route = useRoute()
const router = useRouter()
const toast = useToast()

const post = ref(null)
const isLoading = ref(false)
const error = ref(null)
const isDeleteOpen = ref(false)
const isDeleting = ref(false)
const isLiking = ref(false)

let controller = null

async function load(id) {
  controller?.abort()
  controller = new AbortController()
  const { signal } = controller

  isLoading.value = true
  error.value = null

  try {
    post.value = await fetchPost(id, { signal })
  } catch (failure) {
    if (signal.aborted) {
      return
    }
    post.value = null
    error.value = failure
  } finally {
    if (!signal.aborted) {
      isLoading.value = false
    }
  }
}

// 응답을 기다리는 동안은 다시 누를 수 없다 (연타해도 요청이 하나씩만 간다)
async function toggleLike() {
  if (isLiking.value || !post.value) {
    return
  }

  const target = post.value
  const before = { isLiked: target.isLiked, likeCount: target.likeCount }
  Object.assign(target, toggledLike(before))
  isLiking.value = true

  try {
    const result = await (before.isLiked ? unlikePost(target.id) : likePost(target.id))
    // 그사이 다른 사람이 누른 것까지 서버 개수로 맞춘다
    Object.assign(target, { isLiked: result.liked, likeCount: result.likeCount })
  } catch (failure) {
    Object.assign(target, before)
    toast.add({ severity: 'error', summary: failure.message, life: 5000 })
  } finally {
    isLiking.value = false
  }
}

async function remove() {
  if (isDeleting.value) {
    return
  }

  isDeleting.value = true

  try {
    await deletePost(post.value.id)
    toast.add({ severity: 'success', summary: '글을 지웠어요.', life: 3000 })
    router.replace({ name: 'posts' })
  } catch (failure) {
    isDeleteOpen.value = false
    toast.add({ severity: 'error', summary: failure.message, life: 5000 })
  } finally {
    isDeleting.value = false
  }
}

watch(
  () => route.params.id,
  (id) => {
    if (id) {
      load(id)
    }
  },
  { immediate: true },
)

onBeforeUnmount(() => controller?.abort())
</script>

<template>
  <section class="page">
    <RouterLink :to="{ name: 'posts' }" class="back">
      <ArrowLeft :size="16" aria-hidden="true" />
      자료 목록
    </RouterLink>

    <p v-if="isLoading && !post" class="state">불러오는 중이에요.</p>
    <div v-else-if="error" class="state" role="alert">
      <p v-if="error.status === 404">글이 없거나 볼 수 없어요.</p>
      <template v-else>
        <p>{{ error.message }}</p>
        <Button label="다시 불러오기" size="small" text @click="load(route.params.id)" />
      </template>
    </div>

    <article v-else-if="post" class="post">
      <header class="post-header">
        <div class="badges">
          <BaseBadge>{{ categoryLabel(post.category) }}</BaseBadge>
          <BaseBadge v-if="post.status === 'draft'" variant="deadline">임시 저장</BaseBadge>
          <BaseBadge v-if="post.isHidden" variant="hot">관리자가 숨긴 글</BaseBadge>
          <span v-if="post.company" class="company">{{ post.company.name }}</span>
        </div>
        <h1>{{ post.title }}</h1>
        <div class="meta-row">
          <p class="meta">
            <span class="author">{{ authorName(post.author) }}</span>
            <span>{{ formatDateTime(post.publishedAt ?? post.updatedAt) }}</span>
            <span class="stat"><Heart :size="14" aria-hidden="true" />{{ post.likeCount }}</span>
            <span class="stat">
              <Eye :size="14" aria-hidden="true" />
              <span class="sr-only">조회 수</span>{{ post.viewCount }}
            </span>
          </p>
          <div v-if="post.canEdit || post.canDelete" class="actions">
            <RouterLink v-if="post.canEdit" :to="{ name: 'post-edit', params: { id: post.id } }">
              <Button label="고치기" severity="secondary" outlined size="small" as="span" />
            </RouterLink>
            <Button
              v-if="post.canDelete"
              label="지우기"
              severity="danger"
              outlined
              size="small"
              @click="isDeleteOpen = true"
            />
          </div>
        </div>
      </header>

      <p v-if="!post.body" class="state">본문이 없어요.</p>
      <MdPreview
        v-else
        :id="`post-body-${post.id}`"
        class="body"
        :model-value="post.body"
        language="en-US"
        no-mermaid
        no-katex
        no-echarts
        no-highlight
        no-img-zoom-in
      />

      <div v-if="canLikePost(post)" class="like-row">
        <Button
          :class="['like', { liked: post.isLiked }]"
          severity="secondary"
          outlined
          rounded
          :aria-pressed="post.isLiked"
          :aria-label="post.isLiked ? '좋아요 취소' : '좋아요'"
          :disabled="isLiking"
          @click="toggleLike"
        >
          <Heart :size="18" aria-hidden="true" :fill="post.isLiked ? 'currentColor' : 'none'" />
          <span>{{ post.likeCount }}</span>
        </Button>
      </div>

      <footer v-if="post.tags.length" class="tags">
        <BaseTag
          v-for="tag in post.tags"
          :key="tag"
          :label="tag"
          hash
          :to="{ name: 'posts', query: { tag } }"
        />
      </footer>
    </article>

    <Dialog
      v-model:visible="isDeleteOpen"
      modal
      header="글을 지울까요?"
      :closable="!isDeleting"
      :style="{ width: 'min(400px, calc(100vw - 32px))' }"
    >
      <p class="dialog-text">지운 글은 목록과 검색에서 사라지고 되살릴 수 없어요.</p>
      <template #footer>
        <Button
          label="취소"
          severity="secondary"
          text
          :disabled="isDeleting"
          @click="isDeleteOpen = false"
        />
        <Button label="지우기" severity="danger" :loading="isDeleting" @click="remove" />
      </template>
    </Dialog>
  </section>
</template>

<style scoped>
.like-row {
  display: flex;
  justify-content: center;
}

.like {
  gap: 6px;
  min-width: 88px;
}

.like.liked {
  border-color: var(--color-danger);
  color: var(--color-danger);
}

.page {
  display: flex;
  flex-direction: column;
  gap: 16px;
  max-width: 880px;
  font-size: 14px;
  line-height: 20px;
}

.page p {
  margin: 0;
}

.back {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  align-self: flex-start;
  color: var(--color-text-sub);
  text-decoration: none;
}

.back:hover {
  color: var(--color-text);
}

.state,
.meta,
.company {
  color: var(--color-text-sub);
}

.state {
  padding: 48px 0;
  text-align: center;
}

.post {
  display: flex;
  flex-direction: column;
  gap: 20px;
  padding: 24px;
  border: 1px solid var(--color-border);
  border-radius: var(--radius-card);
  background: var(--color-card);
}

.post-header {
  display: flex;
  flex-direction: column;
  gap: 8px;
  padding-bottom: 16px;
  border-bottom: 1px solid var(--color-border);
}

.badges {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
}

h1 {
  margin: 0;
  font-size: 24px;
  line-height: 32px;
  font-weight: 700;
  overflow-wrap: anywhere;
}

.meta-row {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}

.meta {
  display: flex;
  flex-wrap: wrap;
  gap: 12px;
  font-size: 13px;
}

.author {
  color: var(--color-text);
  font-weight: 700;
}

.stat {
  display: inline-flex;
  align-items: center;
  gap: 4px;
}

.actions {
  display: flex;
  gap: 8px;
}

.body {
  background: transparent;
}

.tags {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}

.dialog-text {
  margin: 0;
}

.sr-only {
  position: absolute;
  width: 1px;
  height: 1px;
  overflow: hidden;
  clip: rect(0 0 0 0);
  white-space: nowrap;
}
</style>
