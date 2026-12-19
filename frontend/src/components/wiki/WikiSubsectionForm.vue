<!-- 하위 섹션 추가. 제목만 받아 만들고, 본문은 만든 뒤 편집기에서 쓴다. -->
<script setup>
import Button from 'primevue/button'
import InputText from 'primevue/inputtext'
import { onMounted, ref } from 'vue'

import { createWikiSection } from '@/api/wiki'
import { HEADING_MAX, headingError } from '@/utils/wiki'

const props = defineProps({
  documentId: { type: Number, required: true },
  parentId: { type: Number, required: true },
  /** 제목 입력 예시 (개인 위키 · 기업 위키가 다르다) */
  placeholder: { type: String, default: '예: 코테 준비, 면접 준비, 포트폴리오' },
})

const emit = defineEmits(['created', 'cancel'])

const heading = ref('')
const error = ref('')
const isSaving = ref(false)
const input = ref(null)

async function submit() {
  if (isSaving.value) {
    return
  }

  error.value = headingError(heading.value)

  if (error.value) {
    return
  }

  isSaving.value = true

  try {
    const section = await createWikiSection(props.documentId, {
      parentId: props.parentId,
      heading: heading.value.trim(),
    })

    emit('created', section)
  } catch (failure) {
    error.value = failure.message
  } finally {
    isSaving.value = false
  }
}

onMounted(() => input.value?.$el?.focus())
</script>

<template>
  <form class="form" @submit.prevent="submit">
    <label class="label" :for="`subsection-${parentId}`">하위 섹션 제목</label>
    <div class="row">
      <InputText
        :id="`subsection-${parentId}`"
        ref="input"
        v-model="heading"
        class="input"
        size="small"
        :maxlength="HEADING_MAX"
        :placeholder="placeholder"
        :invalid="Boolean(error)"
        :aria-describedby="error ? `subsection-${parentId}-error` : undefined"
        @keydown.esc="emit('cancel')"
      />
      <Button type="submit" label="추가" size="small" :loading="isSaving" />
      <Button
        type="button"
        label="취소"
        size="small"
        severity="secondary"
        text
        :disabled="isSaving"
        @click="emit('cancel')"
      />
    </div>
    <p v-if="error" :id="`subsection-${parentId}-error`" class="error" role="alert">
      {{ error }}
    </p>
  </form>
</template>

<style scoped>
.form {
  display: flex;
  flex-direction: column;
  gap: 6px;
  padding: 12px 16px;
  border-left: 3px solid var(--color-surface-green);
}

.label {
  font-size: 13px;
  font-weight: 600;
}

.row {
  display: flex;
  gap: 8px;
}

.input {
  flex: 1;
  min-width: 0;
}

.error {
  margin: 0;
  color: var(--color-danger);
  font-size: 13px;
}
</style>
