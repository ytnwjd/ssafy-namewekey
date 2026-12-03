<!-- 피드백 한 건의 전체 내용 · 스크린샷을 보고 처리 상태와 메모를 바꾼다. -->
<script setup>
import Button from 'primevue/button'
import Dialog from 'primevue/dialog'
import Textarea from 'primevue/textarea'
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'

import { fetchFeedbackScreenshot } from '@/api/admin'
import { formatDateTime } from '@/utils/date'
import {
  categoryLabel,
  changedFields,
  FEEDBACK_STATUSES,
  MAX_MEMO_LENGTH,
  splitContent,
} from '@/utils/feedbackAdmin'

const props = defineProps({
  feedback: { type: Object, required: true },
  isSubmitting: { type: Boolean, required: true },
  error: { type: String, default: '' },
})

const emit = defineEmits(['save', 'close'])

const status = ref(props.feedback.status)
const adminMemo = ref(props.feedback.adminMemo)
const screenshotUrl = ref('')
const screenshotError = ref('')

const content = computed(() => splitContent(props.feedback.content))
const sender = computed(() => {
  const name = props.feedback.user?.name ?? '탈퇴한 사용자'

  return `${name} · ${props.feedback.class?.name ?? '반 없음'}`
})
const changes = computed(() =>
  changedFields(props.feedback, { status: status.value, adminMemo: adminMemo.value }),
)

const controller = new AbortController()

async function loadScreenshot() {
  try {
    const blob = await fetchFeedbackScreenshot(props.feedback.id, { signal: controller.signal })

    screenshotUrl.value = URL.createObjectURL(blob)
  } catch (failure) {
    if (failure.code !== 'REQUEST_CANCELED') {
      screenshotError.value = '스크린샷을 불러오지 못했어요.'
    }
  }
}

function handleSubmit() {
  if (props.isSubmitting || !changes.value) {
    return
  }

  emit('save', changes.value)
}

function handleVisible(visible) {
  if (!visible && !props.isSubmitting) {
    emit('close')
  }
}

onMounted(() => {
  if (props.feedback.hasScreenshot) {
    loadScreenshot()
  }
})

onBeforeUnmount(() => {
  controller.abort()

  if (screenshotUrl.value) {
    URL.revokeObjectURL(screenshotUrl.value)
  }
})
</script>

<template>
  <Dialog
    :visible="true"
    modal
    :header="`${categoryLabel(feedback.category)} 피드백`"
    :draggable="false"
    :closable="!isSubmitting"
    :style="{ width: '640px', maxWidth: 'calc(100vw - 32px)' }"
    @update:visible="handleVisible"
  >
    <form class="form" novalidate @submit.prevent="handleSubmit">
      <p class="meta">
        {{ sender }} · {{ formatDateTime(feedback.createdAt) }}
        <template v-if="feedback.pagePath">
          · <code>{{ feedback.pagePath }}</code></template
        >
      </p>

      <p class="body">{{ content.body }}</p>
      <pre v-if="content.environment" class="environment">{{ content.environment }}</pre>

      <div v-if="feedback.hasScreenshot" class="screenshot">
        <a v-if="screenshotUrl" :href="screenshotUrl" target="_blank" rel="noopener">
          <img :src="screenshotUrl" alt="보낸 사람이 첨부한 스크린샷" />
        </a>
        <p v-else-if="screenshotError" class="error">{{ screenshotError }}</p>
        <p v-else class="meta">스크린샷을 불러오는 중이에요.</p>
      </div>

      <fieldset class="field">
        <legend>처리 상태</legend>
        <div class="statuses">
          <button
            v-for="item in FEEDBACK_STATUSES"
            :key="item.value"
            type="button"
            class="status"
            :aria-pressed="status === item.value"
            :disabled="isSubmitting"
            @click="status = item.value"
          >
            {{ item.label }}
          </button>
        </div>
      </fieldset>

      <div class="field">
        <label for="feedback-memo">처리 메모 <span>관리자끼리만 봐요</span></label>
        <Textarea
          id="feedback-memo"
          v-model="adminMemo"
          rows="3"
          fluid
          :maxlength="MAX_MEMO_LENGTH"
          placeholder="예: 12/4 배포에 반영"
        />
      </div>

      <p v-if="feedback.handledBy" class="meta">마지막 처리: {{ feedback.handledBy.name }}</p>
      <p v-if="error" class="error" role="alert">{{ error }}</p>

      <div class="actions">
        <Button
          type="button"
          label="닫기"
          severity="secondary"
          variant="outlined"
          :disabled="isSubmitting"
          @click="emit('close')"
        />
        <Button type="submit" label="저장" :disabled="!changes" :loading="isSubmitting" />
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

.meta,
.field label span {
  color: var(--color-text-sub);
}

.meta {
  overflow-wrap: anywhere;
}

.body {
  white-space: pre-wrap;
  overflow-wrap: anywhere;
}

.environment {
  margin: 0;
  padding: 10px 12px;
  border-radius: var(--radius-card);
  background: var(--p-surface-100);
  color: var(--color-text-sub);
  font-size: 12px;
  line-height: 18px;
  white-space: pre-wrap;
  overflow-wrap: anywhere;
}

.screenshot img {
  display: block;
  max-width: 100%;
  max-height: 360px;
  border: 1px solid var(--color-border);
  border-radius: var(--radius-card);
}

.field {
  display: flex;
  flex-direction: column;
  gap: 6px;
  margin: 0;
  padding: 0;
  border: 0;
}

.field legend,
.field label {
  padding: 0;
  font-weight: 500;
}

.field label span {
  font-weight: 400;
}

.statuses {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}

.status {
  padding: 6px 16px;
  border: 1px solid var(--color-border);
  border-radius: var(--radius-pill);
  background: var(--color-card);
  color: var(--color-text);
  font: inherit;
  cursor: pointer;
}

.status[aria-pressed='true'] {
  border-color: var(--color-primary-strong);
  background: var(--color-surface-green);
  color: var(--color-primary-strong);
  font-weight: 700;
}

.status:focus-visible {
  outline: 2px solid var(--color-primary-strong);
  outline-offset: 2px;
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
