<!-- 위젯 본문 자리. 불러오는 중 · 실패(다시 시도) · 비어 있음을 같은 모양으로 보여 주고, 아니면 slot을 그린다. -->
<script setup>
import Button from 'primevue/button'

defineProps({
  isLoading: { type: Boolean, default: false },
  error: { type: String, default: '' },
  isEmpty: { type: Boolean, default: false },
  emptyText: { type: String, default: '아직 없어요.' },
})

defineEmits(['retry'])
</script>

<template>
  <p v-if="isLoading" class="state" aria-live="polite">불러오는 중이에요…</p>
  <div v-else-if="error" class="state is-error" role="alert">
    <span>{{ error }}</span>
    <Button label="다시 시도" size="small" severity="secondary" text @click="$emit('retry')" />
  </div>
  <div v-else-if="isEmpty" class="state">
    <span>{{ emptyText }}</span>
    <slot name="empty" />
  </div>
  <slot v-else />
</template>

<style scoped>
.state {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
  margin: 0;
  padding: 12px 0;
  color: var(--color-text-sub);
  font-size: 13px;
  line-height: 20px;
}

.state.is-error {
  color: var(--color-danger);
}
</style>
