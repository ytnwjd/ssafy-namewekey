<!-- 메시지 아래의 시간 · 이모티콘 달기 버튼과, 달린 이모티콘. 선택 창은 여러 개를 고를 수 있게 열어 둔다. -->
<script setup>
import { SmilePlus } from '@lucide/vue'
import Popover from 'primevue/popover'
import { computed, onBeforeUnmount, ref } from 'vue'

import { myReactions, REACTION_EMOJIS, REACTION_MAX, reactionLabel } from '@/utils/chatReactions'

const props = defineProps({
  reactions: { type: Array, default: () => [] },
  userId: { type: Number, default: null },
})

// toggle: 이모티콘 하나를 달거나 뗀다 (emoji, added)
const emit = defineEmits(['toggle', 'open', 'close'])

const picker = ref(null)
const isOpen = ref(false)

const mine = computed(() => new Set(myReactions(props.reactions, props.userId)))
const isFull = computed(() => mine.value.size >= REACTION_MAX)

function toggle(emoji) {
  emit('toggle', emoji, !mine.value.has(emoji))
}

function chipLabel({ emoji, userIds }) {
  const label = `${reactionLabel(emoji)} ${userIds.length}명`

  return mine.value.has(emoji) ? `${label}, 내가 달았어요` : label
}

function onShow() {
  isOpen.value = true
  emit('open')
}

function onHide() {
  isOpen.value = false
  emit('close')
}

// 선택 창이 열린 채 메시지가 사라지면 (방 이동) 닫힘을 알린다
onBeforeUnmount(() => isOpen.value && emit('close'))
</script>

<template>
  <span class="meta">
    <slot />
    <button
      type="button"
      class="add"
      :class="{ open: isOpen }"
      aria-label="이모티콘 달기"
      aria-haspopup="dialog"
      :aria-expanded="isOpen"
      @click="picker.toggle($event)"
    >
      <SmilePlus :size="16" />
    </button>
  </span>

  <span v-if="reactions.length" class="chips">
    <button
      v-for="item in reactions"
      :key="item.emoji"
      type="button"
      class="chip"
      :class="{ mine: mine.has(item.emoji) }"
      :aria-pressed="mine.has(item.emoji)"
      :aria-label="chipLabel(item)"
      :disabled="isFull && !mine.has(item.emoji)"
      @click="toggle(item.emoji)"
    >
      <span aria-hidden="true">{{ item.emoji }}</span>
      <span class="num" aria-hidden="true">{{ item.userIds.length }}</span>
    </button>
  </span>

  <Popover ref="picker" aria-label="이모티콘 고르기" @show="onShow" @hide="onHide">
    <div class="grid">
      <button
        v-for="{ emoji, label } in REACTION_EMOJIS"
        :key="emoji"
        type="button"
        class="choice"
        :class="{ mine: mine.has(emoji) }"
        :aria-pressed="mine.has(emoji)"
        :aria-label="label"
        :title="label"
        :disabled="isFull && !mine.has(emoji)"
        @click="toggle(emoji)"
      >
        {{ emoji }}
      </button>
    </div>
    <p class="count" role="status">
      <span class="num">{{ mine.size }}/{{ REACTION_MAX }}</span>
      {{ isFull ? '다른 것을 달려면 하나를 빼 주세요.' : '' }}
    </p>
  </Popover>
</template>

<style scoped>
.meta {
  display: flex;
  align-items: center;
  gap: 4px;
}

.add {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 24px;
  height: 24px;
  padding: 0;
  border: 0;
  border-radius: 50%;
  background: none;
  color: var(--color-text-sub);
  cursor: pointer;
}

.add:hover,
.add.open {
  background: var(--color-surface-green);
  color: var(--color-primary-strong);
}

.chips {
  display: flex;
  flex-wrap: wrap;
  gap: 4px;
}

.chip {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  min-height: 28px;
  padding: 2px 8px;
  border: 1px solid var(--color-border);
  border-radius: var(--radius-pill);
  background: var(--color-card);
  color: var(--color-text-sub);
  font: inherit;
  font-size: 14px;
  line-height: 20px;
  cursor: pointer;
}

.chip .num {
  font-size: 12px;
}

.chip:hover:not(:disabled) {
  border-color: var(--color-primary-strong);
}

/* 내가 단 것은 배경과 테두리, 굵은 숫자로 함께 알린다 */
.chip.mine {
  border-color: var(--color-primary-strong);
  background: var(--color-surface-green);
  color: var(--color-primary-strong);
  font-weight: 600;
}

.chip:disabled {
  cursor: default;
}

.grid {
  display: grid;
  grid-template-columns: repeat(5, 40px);
  gap: 4px;
}

.choice {
  height: 40px;
  padding: 0;
  border: 1px solid transparent;
  border-radius: var(--radius-control);
  background: none;
  font-size: 20px;
  line-height: 1;
  cursor: pointer;
}

.choice:hover:not(:disabled) {
  background: var(--color-surface-green);
}

.choice.mine {
  border-color: var(--color-primary-strong);
  background: var(--color-surface-green);
}

.choice:disabled {
  opacity: 0.4;
  cursor: default;
}

.count {
  max-width: 216px;
  margin: 8px 0 0;
  color: var(--color-text-sub);
  font-size: 12px;
  line-height: 16px;
}
</style>
