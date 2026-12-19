<script setup>
defineProps({
  modelValue: {
    type: String,
    required: true,
  },
})

const emit = defineEmits(['update:modelValue'])

const tabs = [
  { value: 'all', label: '전체 공고' },
  { value: 'recommended', label: '맞춤 추천' },
  { value: 'scraps', label: '내 스크랩' },
]
</script>

<template>
  <nav class="job-tabs" aria-label="채용 공고 분류">
    <button
      v-for="tab in tabs"
      :key="tab.value"
      type="button"
      class="job-tab"
      :class="{ active: modelValue === tab.value }"
      :aria-pressed="modelValue === tab.value"
      @click="emit('update:modelValue', tab.value)"
    >
      {{ tab.label }}
    </button>
  </nav>
</template>

<style scoped>
.job-tabs {
  display: flex;
  gap: 24px;
  border-bottom: 1px solid var(--color-border);
}

.job-tab {
  padding: 12px 4px;
  border: 0;
  border-bottom: 2px solid transparent;
  background: transparent;
  color: var(--color-text-sub);
  font-size: 14px;
  line-height: 20px;
  font-weight: 500;
  cursor: pointer;
}

.job-tab.active {
  border-bottom-color: var(--color-primary);
  color: var(--color-primary-strong);
  font-weight: 600;
}

.job-tab:hover {
  color: var(--color-primary-strong);
}
</style>
