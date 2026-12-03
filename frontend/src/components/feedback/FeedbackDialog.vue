<!-- 베타 피드백 보내기. 헤더 · 에러 화면에서 열고, 보낸 화면 경로와 브라우저 정보를 함께 보낸다. -->
<script setup>
import Button from 'primevue/button'
import Dialog from 'primevue/dialog'
import Textarea from 'primevue/textarea'
import { useToast } from 'primevue/usetoast'
import { reactive, ref } from 'vue'
import { useRoute } from 'vue-router'

import { sendFeedback } from '@/api/feedback'
import {
  buildFeedbackData,
  createFeedbackForm,
  describeEnvironment,
  FEEDBACK_CATEGORIES,
  feedbackSubmitError,
  hasErrors,
  MAX_CONTENT_LENGTH,
  SCREENSHOT_TYPES,
  validateFeedbackForm,
  validateScreenshot,
} from '@/utils/feedbackForm'

const props = defineProps({
  category: { type: String, default: 'bug' },
  // 에러 화면처럼 사용자가 적지 않아도 알 수 있는 상황. 예: '500 에러 화면'
  context: { type: String, default: '' },
})

const emit = defineEmits(['close'])

const FIELD_IDS = {
  category: 'feedback-category-0',
  content: 'feedback-content',
  screenshot: 'feedback-screenshot',
}

const route = useRoute()
const toast = useToast()

const form = reactive(createFeedbackForm(props.category))
const fieldErrors = ref({})
const submitError = ref('')
const isSubmitting = ref(false)
const fileInput = ref(null)

function selectScreenshot(event) {
  const [file] = event.target.files

  form.screenshot = file ?? null
  fieldErrors.value = { ...fieldErrors.value, screenshot: validateScreenshot(form.screenshot) }
}

function removeScreenshot() {
  form.screenshot = null
  fieldErrors.value = { ...fieldErrors.value, screenshot: '' }

  if (fileInput.value) {
    fileInput.value.value = ''
  }
}

function focusFirstError(errors) {
  const field = Object.keys(FIELD_IDS).find((key) => errors[key])

  if (field) {
    document.getElementById(FIELD_IDS[field])?.focus()
  }
}

async function handleSubmit() {
  if (isSubmitting.value) {
    return
  }

  const errors = validateFeedbackForm(form)

  fieldErrors.value = errors
  submitError.value = ''

  if (hasErrors(errors)) {
    focusFirstError(errors)

    return
  }

  const environment = describeEnvironment({
    navigator: window.navigator,
    screen: window.screen,
    context: props.context,
  })

  isSubmitting.value = true

  try {
    await sendFeedback(buildFeedbackData(form, { pagePath: route.path, environment }))
  } catch (error) {
    const { fields, message } = feedbackSubmitError(error)

    fieldErrors.value = { ...fieldErrors.value, ...fields }
    submitError.value = message
    focusFirstError(fields)

    return
  } finally {
    isSubmitting.value = false
  }

  toast.add({
    severity: 'success',
    summary: '피드백을 보냈어요.',
    detail: '알려 주셔서 고마워요. 확인하고 반영할게요.',
    life: 4000,
  })
  emit('close')
}

function handleVisible(visible) {
  if (!visible && !isSubmitting.value) {
    emit('close')
  }
}
</script>

<template>
  <Dialog
    :visible="true"
    modal
    header="피드백 보내기"
    :draggable="false"
    :closable="!isSubmitting"
    :style="{ width: '520px', maxWidth: 'calc(100vw - 32px)' }"
    @update:visible="handleVisible"
  >
    <form class="form" novalidate @submit.prevent="handleSubmit">
      <p class="hint">
        버그 · 불편한 점 · 아이디어 무엇이든 좋아요. 지금 보던 화면도 같이 전달돼요.
      </p>

      <fieldset
        class="field"
        :aria-describedby="fieldErrors.category ? 'feedback-category-error' : undefined"
      >
        <legend>유형</legend>
        <div class="categories">
          <button
            v-for="(item, index) in FEEDBACK_CATEGORIES"
            :id="`feedback-category-${index}`"
            :key="item.value"
            type="button"
            class="category"
            :aria-pressed="form.category === item.value"
            @click="form.category = item.value"
          >
            {{ item.label }}
          </button>
        </div>
        <span v-if="fieldErrors.category" id="feedback-category-error" class="error">
          {{ fieldErrors.category }}
        </span>
      </fieldset>

      <div class="field">
        <label for="feedback-content">내용</label>
        <Textarea
          id="feedback-content"
          v-model="form.content"
          rows="5"
          fluid
          autofocus
          :maxlength="MAX_CONTENT_LENGTH"
          placeholder="어떤 화면에서 무엇을 했을 때 어떻게 됐는지 적어 주세요."
          :invalid="Boolean(fieldErrors.content)"
          :aria-describedby="
            fieldErrors.content ? 'feedback-content-error' : 'feedback-content-count'
          "
        />
        <span v-if="fieldErrors.content" id="feedback-content-error" class="error">
          {{ fieldErrors.content }}
        </span>
        <span v-else id="feedback-content-count" class="count num">
          {{ form.content.length }} / {{ MAX_CONTENT_LENGTH }}
        </span>
      </div>

      <div class="field">
        <label for="feedback-screenshot"
          >스크린샷 <span>선택 · PNG · JPG · WebP, 5MB 이하</span></label
        >
        <input
          id="feedback-screenshot"
          ref="fileInput"
          type="file"
          :accept="SCREENSHOT_TYPES.join(',')"
          :aria-invalid="Boolean(fieldErrors.screenshot)"
          :aria-describedby="fieldErrors.screenshot ? 'feedback-screenshot-error' : undefined"
          @change="selectScreenshot"
        />
        <div v-if="form.screenshot" class="file">
          <span class="file-name">{{ form.screenshot.name }}</span>
          <Button
            type="button"
            label="빼기"
            severity="secondary"
            variant="text"
            size="small"
            :disabled="isSubmitting"
            @click="removeScreenshot"
          />
        </div>
        <span v-if="fieldErrors.screenshot" id="feedback-screenshot-error" class="error">
          {{ fieldErrors.screenshot }}
        </span>
      </div>

      <p v-if="submitError" class="error" role="alert">{{ submitError }}</p>

      <div class="actions">
        <Button
          type="button"
          label="취소"
          severity="secondary"
          variant="outlined"
          :disabled="isSubmitting"
          @click="emit('close')"
        />
        <Button type="submit" label="보내기" :loading="isSubmitting" />
      </div>
    </form>
  </Dialog>
</template>

<style scoped>
.form {
  display: flex;
  flex-direction: column;
  gap: 16px;
  font-size: 14px;
  line-height: 20px;
}

.form p {
  margin: 0;
}

.hint,
.count,
.field label span {
  color: var(--color-text-sub);
}

.field {
  display: flex;
  flex-direction: column;
  gap: 6px;
  min-width: 0;
  margin: 0;
  padding: 0;
  border: 0;
}

.field label,
.field legend {
  padding: 0;
  font-weight: 500;
}

.field label span {
  font-weight: 400;
}

.categories {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}

.category {
  padding: 6px 16px;
  border: 1px solid var(--color-border);
  border-radius: var(--radius-pill);
  background: var(--color-card);
  color: var(--color-text);
  font: inherit;
  cursor: pointer;
}

.category[aria-pressed='true'] {
  border-color: var(--color-primary-strong);
  background: var(--color-surface-green);
  color: var(--color-primary-strong);
  font-weight: 700;
}

.category:focus-visible {
  outline: 2px solid var(--color-primary-strong);
  outline-offset: 2px;
}

.count {
  align-self: flex-end;
  font-size: 12px;
  line-height: 16px;
}

.file {
  display: flex;
  align-items: center;
  gap: 8px;
  min-width: 0;
}

.file-name {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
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
