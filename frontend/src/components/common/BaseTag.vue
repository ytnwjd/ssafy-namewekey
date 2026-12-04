<!-- 기술 태그 · 해시태그. 링크로 쓸 수 있고, 편집 화면에서는 지우기 버튼을 붙인다. -->
<script setup>
import { X } from '@lucide/vue'
import { computed } from 'vue'
import { RouterLink } from 'vue-router'

import { tagText } from '@/utils/badge'

const props = defineProps({
  label: { type: String, required: true },
  /** 앞에 #을 붙인다 (자료 공유 해시태그) */
  hash: { type: Boolean, default: false },
  /** 코드 글꼴로 쓴다 (기술 이름) */
  code: { type: Boolean, default: false },
  /** 누르면 갈 곳. 있으면 링크로 그린다 */
  to: { type: [String, Object], default: null },
  /** 지우기 버튼을 붙인다. 누르면 remove 이벤트 */
  removable: { type: Boolean, default: false },
})

defineEmits(['remove'])

const text = computed(() => tagText(props.label, props.hash))
</script>

<template>
  <span class="tag" :class="{ 'is-code': code }">
    <RouterLink v-if="to" :to="to" class="text link">{{ text }}</RouterLink>
    <span v-else class="text">{{ text }}</span>

    <button
      v-if="removable"
      type="button"
      class="remove"
      :aria-label="`${text} 지우기`"
      @click="$emit('remove')"
    >
      <X :size="12" aria-hidden="true" />
    </button>
  </span>
</template>

<style scoped>
.tag {
  display: inline-flex;
  align-items: center;
  gap: 2px;
  max-width: 100%;
  padding: 2px 10px;
  border-radius: var(--radius-pill);
  background: var(--color-surface-green);
  color: var(--color-primary-strong);
  font-size: 12px;
  font-weight: 500;
  line-height: 16px;
}

.is-code {
  font-family: var(--font-mono);
}

.text {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.link {
  color: inherit;
  text-decoration: none;
}

.link:hover {
  text-decoration: underline;
}

.link:focus-visible,
.remove:focus-visible {
  outline: 2px solid var(--color-primary-strong);
  outline-offset: 2px;
  border-radius: var(--radius-pill);
}

.remove {
  display: inline-flex;
  margin-right: -4px;
  padding: 2px;
  border: 0;
  border-radius: var(--radius-pill);
  background: transparent;
  color: inherit;
  cursor: pointer;
}

.remove:hover {
  background: color-mix(in srgb, var(--color-primary-strong) 12%, transparent);
}
</style>
