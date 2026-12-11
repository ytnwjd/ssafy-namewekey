<!-- 메인 맨 위 공지 한 줄. 고정 공지가 먼저 오고, 누르면 내용을 펼친다. 공지가 없거나 불러오지 못하면 그리지 않는다. -->
<script setup>
import { ChevronDown, Megaphone } from '@lucide/vue'
import { MdPreview } from 'md-editor-v3'
import 'md-editor-v3/lib/preview.css'
import { onBeforeUnmount, onMounted, ref } from 'vue'

import { fetchNotices } from '@/api/notices'
import { formatDate } from '@/utils/date'

const notice = ref(null)
const isOpen = ref(false)

const controller = new AbortController()

onMounted(async () => {
  try {
    const data = await fetchNotices({ pageSize: 1, signal: controller.signal })
    notice.value = data.results[0] ?? null
  } catch (failure) {
    // 공지는 보조 정보라 실패해도 메인 화면은 그대로 둔다
    if (failure.code !== 'REQUEST_CANCELED') {
      console.error(failure)
    }
  }
})

onBeforeUnmount(() => controller.abort())
</script>

<template>
  <section v-if="notice" class="notice" aria-label="공지">
    <button
      type="button"
      class="summary"
      :aria-expanded="isOpen"
      aria-controls="main-notice-body"
      :disabled="!notice.body"
      @click="isOpen = !isOpen"
    >
      <Megaphone :size="18" class="icon" aria-hidden="true" />
      <span class="label">{{ notice.class ? '우리 반 공지' : '공지' }}</span>
      <span class="title">{{ notice.title }}</span>
      <time class="date" :datetime="notice.createdAt">{{ formatDate(notice.createdAt) }}</time>
      <ChevronDown
        v-if="notice.body"
        :size="18"
        class="chevron"
        :class="{ 'is-open': isOpen }"
        aria-hidden="true"
      />
    </button>
    <MdPreview
      v-if="isOpen && notice.body"
      id="main-notice-body"
      class="body"
      :model-value="notice.body"
      language="en-US"
      no-mermaid
      no-katex
      no-echarts
      no-highlight
      no-img-zoom-in
    />
  </section>
</template>

<style scoped>
.notice {
  border: 1px solid var(--color-border);
  border-radius: var(--radius-card);
  background: var(--color-surface-green);
  font-size: 14px;
  line-height: 20px;
}

.summary {
  display: flex;
  align-items: center;
  gap: 8px;
  width: 100%;
  padding: 12px 16px;
  border: 0;
  background: none;
  color: var(--color-text);
  font: inherit;
  text-align: left;
  cursor: pointer;
}

.summary:disabled {
  cursor: default;
}

.summary:focus-visible {
  outline: 2px solid var(--color-primary-strong);
  outline-offset: -2px;
  border-radius: var(--radius-card);
}

.icon,
.label {
  flex: none;
  color: var(--color-primary-strong);
}

.label {
  font-weight: 700;
}

.title {
  flex: 1;
  min-width: 0;
  /* 좁은 화면에서도 제목이 보이게 두 줄까지 */
  display: -webkit-box;
  overflow: hidden;
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
  font-weight: 700;
  overflow-wrap: anywhere;
}

@media (max-width: 480px) {
  .date {
    display: none;
  }
}

.date {
  flex: none;
  color: var(--color-text-sub);
  font-size: 13px;
}

.chevron {
  flex: none;
  color: var(--color-text-sub);
  transition: transform 0.15s;
}

.chevron.is-open {
  transform: rotate(180deg);
}

.body {
  padding: 0 16px 12px;
  background: transparent;
}
</style>
