<!-- 통합 검색 결과 한 줄. 제목 · 미리보기는 서버가 검색어를 <mark>로 감싸 준 HTML이라 safeHighlight로 다시 막고 넣는다. -->
<script setup>
import { computed } from 'vue'
import { RouterLink } from 'vue-router'

import BaseBadge from '@/components/common/BaseBadge.vue'
import { formatDate, formatDateTime, formatRelative } from '@/utils/date'
import { deadlineLabel } from '@/utils/jobs'
import { categoryLabel } from '@/utils/posts'
import { cleanSnippet, resultLink, safeHighlight } from '@/utils/search'

const props = defineProps({
  kind: { type: String, required: true },
  item: { type: Object, required: true },
})

const titleHtml = computed(() => safeHighlight(props.item.titleHtml))
const snippetHtml = computed(() => cleanSnippet(safeHighlight(props.item.snippetHtml)))
const to = computed(() => resultLink(props.kind, props.item))
</script>

<template>
  <RouterLink :to="to" class="result">
    <div class="top">
      <template v-if="kind === 'wiki'">
        <BaseBadge :variant="item.docType === 'company' ? 'green' : 'neutral'">
          {{ item.docType === 'company' ? '기업 위키' : '개인 위키' }}
        </BaseBadge>
      </template>
      <BaseBadge v-else-if="kind === 'posts'">{{ categoryLabel(item.category) }}</BaseBadge>
      <span v-else class="company">{{ item.companyName }}</span>
    </div>

    <!-- eslint-disable-next-line vue/no-v-html -- safeHighlight가 <mark> 말고는 모두 글자로 바꾼다 -->
    <p class="title" v-html="titleHtml" />
    <!-- eslint-disable-next-line vue/no-v-html -- 위와 같다 -->
    <p v-if="item.snippetHtml" class="snippet" v-html="snippetHtml" />

    <p class="meta">
      <template v-if="kind === 'wiki'">
        <time
          v-if="item.updatedAt"
          :datetime="item.updatedAt"
          :title="formatDateTime(item.updatedAt)"
        >
          {{ formatRelative(item.updatedAt) }} 고침
        </time>
      </template>
      <template v-else-if="kind === 'posts'">
        <span>{{ item.authorName ?? '탈퇴한 사용자' }}</span>
        <template v-if="item.publishedAt">
          <span aria-hidden="true">·</span>
          <time :datetime="item.publishedAt">{{ formatDate(item.publishedAt) }}</time>
        </template>
      </template>
      <template v-else>
        <span v-if="item.location">{{ item.location }}</span>
        <span v-if="item.location" aria-hidden="true">·</span>
        <span>{{ deadlineLabel(item) }}</span>
      </template>
    </p>
  </RouterLink>
</template>

<style scoped>
.result {
  display: flex;
  flex-direction: column;
  gap: 6px;
  padding: 14px 16px;
  border-radius: var(--radius-card);
  color: var(--color-text);
  text-decoration: none;
  transition: background-color 0.15s;
}

.result:hover {
  background: var(--color-surface-green);
}

.result:focus-visible {
  outline: 2px solid var(--color-primary-strong);
  outline-offset: -2px;
}

.result p {
  margin: 0;
}

.top {
  display: flex;
  align-items: center;
  gap: 8px;
}

.company,
.meta {
  color: var(--color-text-sub);
  font-size: 13px;
  line-height: 18px;
}

.meta {
  display: flex;
  flex-wrap: wrap;
  gap: 4px;
}

.title {
  font-size: 16px;
  line-height: 24px;
  font-weight: 700;
  overflow-wrap: anywhere;
}

.snippet {
  display: -webkit-box;
  overflow: hidden;
  color: var(--color-text-sub);
  overflow-wrap: anywhere;
  -webkit-box-orient: vertical;
  -webkit-line-clamp: 2;
  line-clamp: 2;
}

.result :deep(mark) {
  padding: 0 1px;
  border-radius: 2px;
  background: var(--color-surface-green);
  color: var(--color-primary-strong);
  font-weight: 700;
}

.result:hover :deep(mark) {
  background: var(--color-card);
}
</style>
