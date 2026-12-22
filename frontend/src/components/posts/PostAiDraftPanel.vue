<!-- 자료 작성 화면의 AI 초안. 메모를 붙여 넣으면 제목 · 본문 · 태그 초안을 만들어 부모에게 넘긴다 (저장은 부모가). -->
<script setup>
import { Sparkles } from '@lucide/vue'
import Button from 'primevue/button'
import Textarea from 'primevue/textarea'
import { computed, ref } from 'vue'

import { createPostAiDraft } from '@/api/posts'
import {
  aiFailure,
  MEMO_MAX,
  memoError,
  remainingOf,
  requestAiDraft,
  STALE_DRAFT_MESSAGE,
} from '@/utils/postAi'

const props = defineProps({
  /** 지금 고른 종류. 비어 있으면 먼저 고르게 한다 */
  category: { type: String, default: '' },
  /** 오늘 사용량 { used, limit }. 모르면 null */
  usage: { type: Object, default: null },
  disabled: { type: Boolean, default: false },
})

// busy: 초안을 만드는 동안 true (부모는 그동안 종류를 못 바꾸게 막는다)
const emit = defineEmits(['apply', 'usage', 'busy'])

const open = ref(false)
const memo = ref('')
const error = ref('')
const isLoading = ref(false)

const remaining = computed(() => remainingOf(props.usage))
const canGenerate = computed(() => !props.disabled && !isLoading.value && remaining.value !== 0)

async function generate() {
  if (!canGenerate.value) {
    return
  }
  if (!props.category) {
    error.value = '종류를 먼저 골라 주세요. 종류에 맞춰 본문 틀을 만들어요.'
    return
  }
  error.value = memoError(memo.value)
  if (error.value) {
    return
  }

  isLoading.value = true
  emit('busy', true)
  try {
    const { result, stale } = await requestAiDraft({
      category: props.category,
      memo: memo.value,
      create: createPostAiDraft,
      currentCategory: () => props.category,
    })
    emit('usage', result.usage)
    if (stale) {
      error.value = STALE_DRAFT_MESSAGE
      return
    }
    emit('apply', result)
  } catch (failure) {
    const { message, limitReached } = aiFailure(failure)
    error.value = message
    if (limitReached && props.usage) {
      emit('usage', { ...props.usage, used: props.usage.limit })
    }
  } finally {
    isLoading.value = false
    emit('busy', false)
  }
}
</script>

<template>
  <section class="ai" :class="{ 'is-open': open }">
    <button type="button" class="toggle" :aria-expanded="open" @click="open = !open">
      <Sparkles :size="16" aria-hidden="true" />
      <span>메모로 AI 초안 만들기</span>
      <span v-if="remaining !== null" class="count">오늘 {{ remaining }}번 남음</span>
    </button>

    <div v-if="open" class="body">
      <p class="hint">
        문제 풀이 메모, 면접 후기, 공부한 내용을 붙여 넣으면 종류에 맞춰 제목 · 본문 · 태그를 채워
        줘요. 메모에 없는 내용은 만들지 않아요. 채운 뒤 고쳐서 저장해 주세요.
      </p>
      <Textarea
        v-model="memo"
        :maxlength="MEMO_MAX"
        rows="6"
        auto-resize
        :disabled="disabled || isLoading"
        placeholder="예: 백준 1260 DFS와 BFS. 인접 리스트를 정렬하지 않아 틀렸다…"
        aria-label="AI 초안에 쓸 메모"
      />
      <div class="footer">
        <span class="length"
          >{{ memo.length.toLocaleString() }} / {{ MEMO_MAX.toLocaleString() }}</span
        >
        <Button
          type="button"
          label="초안 만들기"
          size="small"
          :loading="isLoading"
          :disabled="!canGenerate"
          @click="generate"
        />
      </div>
      <p v-if="error" class="error" role="alert">{{ error }}</p>
      <p v-else-if="remaining === 0" class="error">오늘 쓸 수 있는 횟수를 다 썼어요.</p>
    </div>
  </section>
</template>

<style scoped>
.ai {
  border: 1px solid var(--color-border);
  border-radius: var(--radius-control);
  background: var(--color-card);
}

.toggle {
  display: flex;
  align-items: center;
  gap: 6px;
  width: 100%;
  padding: 10px 14px;
  border: 0;
  background: transparent;
  color: var(--color-primary-strong);
  font: inherit;
  font-weight: 700;
  cursor: pointer;
}

.count {
  margin-left: auto;
  color: var(--color-text-sub);
  font-size: 13px;
  font-weight: 400;
}

.body {
  display: flex;
  flex-direction: column;
  gap: 8px;
  padding: 0 14px 14px;
}

.hint,
.length {
  margin: 0;
  color: var(--color-text-sub);
  font-size: 13px;
}

.footer {
  display: flex;
  align-items: center;
  justify-content: space-between;
}

.error {
  margin: 0;
  color: var(--color-danger);
  font-size: 13px;
}
</style>
