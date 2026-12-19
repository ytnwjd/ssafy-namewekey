<!-- 위키 섹션 하나. 본문은 Markdown으로 그리고, 숨긴 섹션은 본문 대신 안내를 보여 준다. -->
<script setup>
import { ChevronDown, ChevronUp, History, Lock, Pencil, Trash2 } from '@lucide/vue'
import { MdPreview } from 'md-editor-v3'
import 'md-editor-v3/lib/preview.css'
import Button from 'primevue/button'
import { defineAsyncComponent } from 'vue'
import { RouterLink } from 'vue-router'

import { EDIT_SCOPE_LABEL, sectionAnchor } from '@/utils/wiki'

// 편집기는 크니까 편집을 누를 때 불러온다
const WikiSectionEditor = defineAsyncComponent(
  () => import('@/components/wiki/WikiSectionEditor.vue'),
)

defineProps({
  section: { type: Object, required: true },
  /** 목차 번호 (1, 1.2) */
  number: { type: String, required: true },
  /** 하위 섹션이면 제목 단계를 하나 내린다 */
  isChild: { type: Boolean, default: false },
  documentId: { type: Number, required: true },
  /** 지금 편집 중인 섹션인지 */
  isEditing: { type: Boolean, default: false },
  /** 개인 위키 주인이면 편집 권한을 바꿀 수 있다 */
  canChangeScope: { type: Boolean, default: false },
  /** 주인이 추가한 하위 섹션이면 위 · 아래로 옮기거나 지울 수 있다 */
  canManage: { type: Boolean, default: false },
  /** 맨 위 · 맨 아래 하위 섹션이면 그쪽으로는 못 옮긴다 */
  isFirst: { type: Boolean, default: false },
  isLast: { type: Boolean, default: false },
  /** 순서 변경 · 삭제 요청 중이면 버튼을 잠근다 */
  isBusy: { type: Boolean, default: false },
})

defineEmits(['edit', 'saved', 'cancel', 'refreshed', 'dirty', 'move', 'remove'])
</script>

<template>
  <section :id="sectionAnchor(section.id)" class="section" :class="{ 'is-child': isChild }">
    <div class="heading-row">
      <component :is="isChild ? 'h3' : 'h2'" class="heading">
        <span class="number">{{ number }}.</span>
        {{ section.heading }}
      </component>

      <span
        v-if="section.editScope === 'owner'"
        class="scope"
        :title="`편집 권한: ${EDIT_SCOPE_LABEL.owner}`"
      >
        <Lock :size="12" aria-hidden="true" />
        {{ EDIT_SCOPE_LABEL.owner }}
      </span>

      <RouterLink
        v-if="!isEditing"
        class="history"
        :to="{ name: 'wiki-history', params: { id: documentId }, query: { section: section.id } }"
        :aria-label="`${section.heading} 편집 이력`"
      >
        <History :size="14" aria-hidden="true" />
        이력
      </RouterLink>

      <Button
        v-if="section.canEdit && !isEditing"
        class="edit"
        size="small"
        severity="secondary"
        text
        :aria-label="`${section.heading} 편집`"
        @click="$emit('edit', section.id)"
      >
        <Pencil :size="14" aria-hidden="true" />
        편집
      </Button>

      <div v-if="canManage && !isEditing" class="manage">
        <Button
          size="small"
          severity="secondary"
          text
          :disabled="isFirst || isBusy"
          :aria-label="`${section.heading} 위로`"
          title="위로"
          @click="$emit('move', -1)"
        >
          <ChevronUp :size="16" aria-hidden="true" />
        </Button>
        <Button
          size="small"
          severity="secondary"
          text
          :disabled="isLast || isBusy"
          :aria-label="`${section.heading} 아래로`"
          title="아래로"
          @click="$emit('move', 1)"
        >
          <ChevronDown :size="16" aria-hidden="true" />
        </Button>
        <Button
          size="small"
          severity="danger"
          text
          :disabled="isBusy"
          :aria-label="`${section.heading} 삭제`"
          title="삭제"
          @click="$emit('remove')"
        >
          <Trash2 :size="16" aria-hidden="true" />
        </Button>
      </div>
    </div>

    <WikiSectionEditor
      v-if="isEditing"
      :document-id="documentId"
      :section="section"
      :can-change-scope="canChangeScope"
      @saved="$emit('saved', $event)"
      @cancel="$emit('cancel')"
      @refreshed="$emit('refreshed', $event)"
      @dirty="$emit('dirty', $event)"
    />
    <p v-else-if="section.isHidden" class="notice">관리자가 숨긴 섹션이에요.</p>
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

.heading-row {
  display: flex;
  align-items: center;
  gap: 8px;
  padding-bottom: 6px;
  border-bottom: 1px solid var(--color-border);
}

.is-child .heading-row {
  border-bottom: 0;
  padding-bottom: 0;
}

.heading {
  display: flex;
  gap: 6px;
  margin: 0;
  font-size: 20px;
  font-weight: 700;
  line-height: 28px;
}

.is-child .heading {
  font-size: 16px;
  line-height: 24px;
}

.scope {
  display: inline-flex;
  align-items: center;
  gap: 2px;
  color: var(--color-text-sub);
  font-size: 12px;
}

.history {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  margin-left: auto;
  color: var(--color-text-sub);
  font-size: 13px;
  text-decoration: none;
}

.history:hover {
  color: var(--color-primary-strong);
}

.edit {
  gap: 4px;
}

.manage {
  display: flex;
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
