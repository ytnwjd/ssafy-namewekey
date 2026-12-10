<script setup>
import { ref, watch } from 'vue'
import Button from 'primevue/button'
import Textarea from 'primevue/textarea'

const props = defineProps({
  memo: {
    type: String,
    default: '',
  },
  isSubmitting: {
    type: Boolean,
    default: false,
  },
})

const emit = defineEmits(['save'])

const draft = ref(props.memo ?? '')

watch(
  () => props.memo,
  (value) => {
    draft.value = value ?? ''
  },
)
</script>

<template>
  <section class="memo-section">
    <label class="memo-label">
      내 메모

      <Textarea
        v-model="draft"
        rows="3"
        maxlength="2000"
        placeholder="지원 일정이나 준비할 내용을 기록하세요."
        :disabled="isSubmitting"
      />
    </label>

    <div class="memo-footer">
      <span class="memo-count"> {{ draft.length }} / 2000 </span>

      <Button
        type="button"
        label="메모 저장"
        size="small"
        outlined
        :loading="isSubmitting"
        :disabled="draft === (memo ?? '')"
        @click="emit('save', draft)"
      />
    </div>
  </section>
</template>

<style scoped>
.memo-section,
.memo-label {
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.memo-section {
  padding-top: 12px;
  border-top: 1px solid var(--color-border);
}

.memo-label {
  font-size: 14px;
  font-weight: 600;
  line-height: 20px;
}

.memo-footer {
  display: flex;
  justify-content: space-between;
  align-items: center;
}

.memo-count {
  color: var(--color-text-sub);
  font-size: 12px;
  font-variant-numeric: tabular-nums;
}
</style>
