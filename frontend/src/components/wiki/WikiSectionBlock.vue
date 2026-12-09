<!-- 위키 섹션 하나. 본문은 Markdown으로 그리고, 숨긴 섹션은 본문 대신 안내를 보여 준다. -->
<script setup>
import { MdPreview } from 'md-editor-v3'
import 'md-editor-v3/lib/preview.css'

import { sectionAnchor } from '@/utils/wiki'

defineProps({
  section: { type: Object, required: true },
  /** 목차 번호 (1, 1.2) */
  number: { type: String, required: true },
  /** 하위 섹션이면 제목 단계를 하나 내린다 */
  isChild: { type: Boolean, default: false },
})
</script>

<template>
  <section :id="sectionAnchor(section.id)" class="section" :class="{ 'is-child': isChild }">
    <component :is="isChild ? 'h3' : 'h2'" class="heading">
      <span class="number">{{ number }}.</span>
      {{ section.heading }}
    </component>

    <p v-if="section.isHidden" class="notice">관리자가 숨긴 섹션이에요.</p>
    <p v-else-if="!section.body" class="notice">아직 내용이 없어요.</p>
    <MdPreview
      v-else
      :id="`wiki-section-${section.id}`"
      class="body"
      :model-value="section.body"
      language="en-US"
      no-mermaid
      no-katex
      no-echarts
      no-highlight
      no-img-zoom-in
    />

    <slot />
  </section>
</template>

<style scoped>
.section {
  display: flex;
  flex-direction: column;
  gap: 8px;
  scroll-margin-top: 80px;
}

.heading {
  display: flex;
  gap: 6px;
  margin: 0;
  padding-bottom: 6px;
  border-bottom: 1px solid var(--color-border);
  font-size: 20px;
  font-weight: 700;
  line-height: 28px;
}

.is-child .heading {
  border-bottom: 0;
  font-size: 16px;
  line-height: 24px;
}

.is-child {
  padding-left: 16px;
  border-left: 3px solid var(--color-surface-green);
}

.number {
  color: var(--color-primary);
}

.notice {
  margin: 0;
  color: var(--color-text-sub);
}

.body {
  background: transparent;
}

.body :deep(.md-editor-preview-wrapper) {
  padding: 0;
}

.body :deep(.md-editor-preview) {
  color: var(--color-text);
  font-family: var(--font-sans);
}

/* 섹션 제목 바로 아래라 본문 첫 줄의 위 여백은 뺀다 */
.body :deep(.md-editor-preview > :first-child) {
  margin-top: 0;
}
</style>
