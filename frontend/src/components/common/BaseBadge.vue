<!-- 상태 · 역할을 짧게 보여 주는 알약 배지. 색 조합은 디자인 시스템의 컴포넌트 적용 예를 따른다. -->
<script setup>
import { BADGE_VARIANTS } from '@/utils/badge'

defineProps({
  variant: {
    type: String,
    default: 'neutral',
    validator: (value) => BADGE_VARIANTS.includes(value),
  },
})
</script>

<template>
  <span class="badge" :class="`is-${variant}`">
    <slot />
  </span>
</template>

<style scoped>
.badge {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  padding: 2px 10px;
  border-radius: var(--radius-pill);
  font-size: 12px;
  font-weight: 500;
  line-height: 16px;
  white-space: nowrap;
}

.is-neutral {
  background: var(--p-surface-100);
  color: var(--color-text-sub);
}

.is-green {
  background: var(--color-surface-green);
  color: var(--color-primary-strong);
}

.is-owned {
  background: var(--color-primary-light);
  color: var(--color-text);
}

.is-missing {
  background: var(--color-surface-peach);
  color: var(--color-accent-strong);
}

.is-hot {
  background: var(--color-accent);
  color: var(--color-text);
  font-weight: 700;
}

.is-deadline {
  background: var(--color-highlight);
  color: var(--color-text);
}
</style>
