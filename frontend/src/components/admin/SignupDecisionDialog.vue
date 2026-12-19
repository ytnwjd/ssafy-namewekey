<!-- 가입 승인 · 거절 확인. 되돌릴 수 없으므로 한 번 더 묻는다. -->
<script setup>
import Button from 'primevue/button'
import Dialog from 'primevue/dialog'
import Textarea from 'primevue/textarea'
import { computed, ref } from 'vue'

const REASON_MAX_LENGTH = 200

const props = defineProps({
  target: { type: Object, required: true },
  isReject: { type: Boolean, required: true },
  isSubmitting: { type: Boolean, required: true },
  error: { type: String, default: '' },
})

const emit = defineEmits(['confirm', 'close'])

const reason = ref('')
const reasonError = ref('')

const title = computed(
  () => `${props.target.name} 님 가입을 ${props.isReject ? '거절' : '승인'}할까요?`,
)

function handleSubmit() {
  if (props.isSubmitting) {
    return
  }

  const value = reason.value.trim()

  if (props.isReject && !value) {
    reasonError.value = '거절 사유를 입력해 주세요.'
    document.getElementById('reject-reason')?.focus()

    return
  }

  reasonError.value = ''
  emit('confirm', value)
}

function handleVisible(visible) {
  if (!visible && !props.isSubmitting) {
    emit('close')
  }
}
</script>

<template>
  <Dialog
    :visible="true"
    modal
    :header="title"
    :draggable="false"
    :closable="!isSubmitting"
    :style="{ width: '480px', maxWidth: 'calc(100vw - 32px)' }"
    @update:visible="handleVisible"
  >
    <form class="form" novalidate @submit.prevent="handleSubmit">
      <p class="target">{{ target.email }} · {{ target.class?.name ?? '반 없음' }}</p>

      <div v-if="isReject" class="field">
        <label for="reject-reason">거절 사유 <span>신청자에게 그대로 보여요</span></label>
        <Textarea
          id="reject-reason"
          v-model="reason"
          rows="3"
          fluid
          autofocus
          :maxlength="REASON_MAX_LENGTH"
          :invalid="Boolean(reasonError)"
          :aria-describedby="reasonError ? 'reject-reason-error' : undefined"
        />
        <span v-if="reasonError" id="reject-reason-error" class="error">{{ reasonError }}</span>
      </div>
      <p v-else>승인하면 바로 서비스를 이용할 수 있어요. 반 명단과 맞는지 확인해 주세요.</p>

      <p v-if="error" class="error" role="alert">{{ error }}</p>

      <div class="actions">
        <Button
          type="button"
          label="취소"
          severity="secondary"
          variant="outlined"
          :disabled="isSubmitting"
          @click="emit('close')"
        />
        <Button
          type="submit"
          :label="isReject ? '거절하기' : '승인하기'"
          :severity="isReject ? 'danger' : undefined"
          :loading="isSubmitting"
        />
      </div>
    </form>
  </Dialog>
</template>

<style scoped>
.form {
  display: flex;
  flex-direction: column;
  gap: 14px;
  font-size: 14px;
  line-height: 20px;
}

.form p {
  margin: 0;
}

.target,
.field label span {
  color: var(--color-text-sub);
}

.target {
  overflow-wrap: anywhere;
}

.field {
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.field label {
  font-weight: 500;
}

.field label span {
  font-weight: 400;
}

.error {
  color: var(--color-danger);
}

.actions {
  display: flex;
  justify-content: flex-end;
  gap: 8px;
}
</style>
