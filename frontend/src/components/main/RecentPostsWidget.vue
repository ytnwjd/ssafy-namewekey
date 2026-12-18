<!-- 최근 공유 자료. 자료 올리기 버튼과 함께. -->
<script setup>
import Button from 'primevue/button'
import { RouterLink } from 'vue-router'

import BaseCard from '@/components/common/BaseCard.vue'
import WidgetState from '@/components/main/WidgetState.vue'
import { formatRelative } from '@/utils/date'
import { authorName, categoryLabel } from '@/utils/posts'

defineProps({
  posts: { type: Array, default: () => [] },
  isLoading: { type: Boolean, default: false },
  error: { type: String, default: '' },
})

defineEmits(['retry'])
</script>

<template>
  <BaseCard as="section" title="최근 공유 자료" title-tag="h2">
    <template #actions>
      <RouterLink :to="{ name: 'posts' }" class="more">전체 보기</RouterLink>
    </template>

    <WidgetState
      :is-loading="isLoading"
      :error="error"
      :is-empty="!posts.length"
      empty-text="아직 공유된 자료가 없어요."
      @retry="$emit('retry')"
    >
      <ul class="list">
        <li v-for="post in posts" :key="post.id">
          <RouterLink :to="{ name: 'post-detail', params: { id: String(post.id) } }">
            <span class="title">{{ post.title }}</span>
            <span class="meta">
              {{ categoryLabel(post.category) }} · {{ authorName(post.author) }} ·
              {{ formatRelative(post.publishedAt) }}
            </span>
          </RouterLink>
        </li>
      </ul>
    </WidgetState>

    <Button as="router-link" :to="{ name: 'post-new' }" label="자료 올리기" class="upload" />
  </BaseCard>
</template>

<style scoped>
.more {
  color: var(--color-text-sub);
  font-size: 12px;
}

.list {
  display: flex;
  flex-direction: column;
  gap: 10px;
  margin: 0;
  padding: 0;
  list-style: none;
}

.list a {
  display: flex;
  flex-direction: column;
  gap: 2px;
  color: var(--color-text);
  text-decoration: none;
}

.title {
  overflow: hidden;
  font-size: 14px;
  line-height: 20px;
  font-weight: 500;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.list a:hover .title {
  text-decoration: underline;
}

.meta {
  color: var(--color-text-sub);
  font-size: 12px;
  line-height: 16px;
}

.upload {
  text-decoration: none;
  align-self: stretch;
  border-color: var(--color-accent);
  background: var(--color-accent);
  color: var(--color-text);
}
</style>
