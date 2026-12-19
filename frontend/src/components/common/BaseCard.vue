<!-- 흰 카드. 제목 · 오른쪽 버튼 자리 · 본문 슬롯을 두고, 누를 수 있는 카드는 hover로 알린다. -->
<script setup>
defineProps({
  /** 카드를 그릴 태그. 목록 항목이면 article, 화면 구역이면 section */
  as: { type: String, default: 'div' },
  title: { type: String, default: '' },
  /** 제목 태그. 화면의 제목 단계에 맞춰 바꾼다 */
  titleTag: { type: String, default: 'h3' },
  /** 카드 전체를 누를 수 있으면 hover · 포커스 모양을 켠다 */
  interactive: { type: Boolean, default: false },
})
</script>

<template>
  <component :is="as" class="card" :class="{ 'is-interactive': interactive }">
    <header v-if="title || $slots.title || $slots.actions" class="head">
      <component :is="titleTag" v-if="title || $slots.title" class="title">
        <slot name="title">{{ title }}</slot>
      </component>
      <div v-if="$slots.actions" class="actions">
        <slot name="actions" />
      </div>
    </header>

    <slot />
  </component>
</template>

<style scoped>
.card {
  display: flex;
  flex-direction: column;
  gap: 12px;
  padding: 16px;
  border: 1px solid var(--color-border);
  border-radius: var(--radius-card);
  background: var(--color-card);
  box-shadow: var(--shadow-card);
}

.head {
  display: flex;
  align-items: center;
  gap: 8px;
}

.title {
  margin: 0;
  color: var(--color-text);
  font-size: 16px;
  font-weight: 600;
  line-height: 24px;
}

.actions {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-left: auto;
}

.is-interactive {
  transition:
    border-color 0.15s,
    box-shadow 0.15s;
}

.is-interactive:hover,
.is-interactive:focus-within {
  border-color: var(--color-primary-light);
  box-shadow: var(--shadow-pop);
}
</style>
