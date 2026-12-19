<!-- 최근 위키 소식. 누가 누구 위키의 어느 섹션을 고쳤는지, 누르면 그 섹션으로 간다. -->
<script setup>
import { RouterLink } from 'vue-router'

import BaseCard from '@/components/common/BaseCard.vue'
import WidgetState from '@/components/main/WidgetState.vue'
import { formatRelative } from '@/utils/date'
import { sectionAnchor } from '@/utils/wiki'

defineProps({
  edits: { type: Array, default: () => [] },
  isLoading: { type: Boolean, default: false },
  error: { type: String, default: '' },
})

defineEmits(['retry'])

function sectionLocation(edit) {
  return {
    name: 'wiki-document',
    params: { id: String(edit.document.id) },
    hash: `#${sectionAnchor(edit.sectionId)}`,
  }
}
</script>

<template>
  <BaseCard as="section" title="최근 위키 소식" title-tag="h2">
    <template #actions>
      <RouterLink :to="{ name: 'wiki' }" class="more">위키 가기</RouterLink>
    </template>

    <WidgetState
      :is-loading="isLoading"
      :error="error"
      :is-empty="!edits.length"
      empty-text="아직 고친 위키가 없어요."
      @retry="$emit('retry')"
    >
      <ul class="list">
        <li v-for="edit in edits" :key="edit.id">
          <RouterLink :to="sectionLocation(edit)">
            <span class="title">
              <b>{{ edit.document.title }}</b> 위키 · {{ edit.heading }}
            </span>
            <span v-if="edit.summary" class="summary">{{ edit.summary }}</span>
            <span class="meta">
              {{ edit.editor?.name ?? '탈퇴한 사용자' }} · {{ formatRelative(edit.createdAt) }}
            </span>
          </RouterLink>
        </li>
      </ul>
    </WidgetState>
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
  text-overflow: ellipsis;
  white-space: nowrap;
}

.summary {
  overflow: hidden;
  color: var(--color-text);
  font-size: 12px;
  line-height: 18px;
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
</style>
