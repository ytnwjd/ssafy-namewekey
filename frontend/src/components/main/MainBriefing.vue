<!-- 상단 브리핑. "OO님, 오늘의 취준 브리핑이에요"와 우리 반 숫자 요약. -->
<script setup>
import { computed } from 'vue'

import { briefingSummary } from '@/utils/main'

const props = defineProps({
  name: { type: String, default: '' },
  briefing: { type: Object, default: null },
})

const summary = computed(
  () => briefingSummary(props.briefing) || '우리 반 자료 · 위키 · 채용 소식을 한 곳에서 보세요.',
)
</script>

<template>
  <section class="briefing" aria-labelledby="main-briefing-title">
    <h1 id="main-briefing-title">{{ name ? `${name}님, ` : '' }}오늘의 취준 브리핑이에요</h1>
    <p>{{ summary }}</p>
  </section>
</template>

<style scoped>
.briefing {
  display: flex;
  flex-direction: column;
  gap: 6px;
}

h1 {
  margin: 0;
  font-size: 28px;
  line-height: 36px;
  font-weight: 700;
}

p {
  margin: 0;
  color: var(--color-text-sub);
  font-size: 15px;
  line-height: 24px;
}

@media (max-width: 640px) {
  h1 {
    font-size: 22px;
    line-height: 30px;
  }
}
</style>
