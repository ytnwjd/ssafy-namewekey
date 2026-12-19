<!-- 공지 쓰기 · 고치기 창. 루트는 새 공지의 범위(모든 반 · 특정 반)를 고르고, 반장 공지는 자기 반으로 들어간다. -->
<script setup>
import Button from 'primevue/button'
import Checkbox from 'primevue/checkbox'
import Dialog from 'primevue/dialog'
import InputText from 'primevue/inputtext'
import Select from 'primevue/select'
import Textarea from 'primevue/textarea'
import { computed, ref } from 'vue'

import { useAuthStore } from '@/stores/auth'
import {
  changedNoticeFields,
  createNoticeDraft,
  NOTICE_BODY_MAX,
  NOTICE_TITLE_MAX,
  noticeScope,
  noticeTitleError,
} from '@/utils/noticeAdmin'

const props = defineProps({
  /** 고칠 공지. null이면 새 공지 */
  notice: { type: Object, default: null },
  /** 루트가 고를 수 있는 반 목록 */
  classes: { type: Array, default: () => [] },
  isSubmitting: { type: Boolean, default: false },
  error: { type: String, default: '' },
})

const emit = defineEmits(['save', 'close'])

const auth = useAuthStore()

const draft = ref(createNoticeDraft(props.notice))
const showErrors = ref(false)

const isNew = computed(() => !props.notice)
const titleError = computed(() => (showErrors.value ? noticeTitleError(draft.value.title) : ''))
const scopeOptions = computed(() => [{ id: null, name: '모든 반' }, ...props.classes])
const scopeText = computed(() =>
  isNew.value ? (auth.user?.class?.name ?? '') : noticeScope(props.notice),
)

function handleSubmit() {
  if (props.isSubmitting) {
    return
  }

  showErrors.value = true
  if (noticeTitleError(draft.value.title)) {
    document.getElementById('notice-title')?.focus()
    return
  }

  if (isNew.value) {
    emit('save', {
      title: draft.value.title.trim(),
      body: draft.value.body,
      isPinned: draft.value.isPinned,
      // 반장이 보내도 서버가 자기 반으로 넣지만, 보내지 않는다
      classId: auth.isRoot ? draft.value.classId : undefined,
    })
    return
  }

  const changes = changedNoticeFields(props.notice, draft.value)
  if (changes) {
    emit('save', changes)
  } else {
    emit('close')
  }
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
    :header="isNew ? '공지 쓰기' : '공지 고치기'"
    :draggable="false"
    :closable="!isSubmitting"
    :style="{ width: '560px', maxWidth: 'calc(100vw - 32px)' }"
    @update:visible="handleVisible"
  >
    <form class="form" novalidate @submit.prevent="handleSubmit">
      <div class="field">
        <label :for="isNew && auth.isRoot ? 'notice-scope' : undefined">공지 범위</label>
        <Select
          v-if="isNew && auth.isRoot"
          v-model="draft.classId"
          input-id="notice-scope"
          :options="scopeOptions"
          option-label="name"
          option-value="id"
          :disabled="isSubmitting"
        />
        <p v-else class="scope">{{ scopeText }}</p>
      </div>

      <div class="field">
        <label for="notice-title">제목</label>
        <InputText
          id="notice-title"
          v-model="draft.title"
          :maxlength="NOTICE_TITLE_MAX"
          :invalid="Boolean(titleError)"
          :aria-describedby="titleError ? 'notice-title-error' : undefined"
          :disabled="isSubmitting"
          placeholder="예: 12/12(금) 모의 면접 안내"
        />
        <p v-if="titleError" id="notice-title-error" class="error">{{ titleError }}</p>
      </div>

      <div class="field">
        <label for="notice-body">내용 <span class="sub">(Markdown, 선택)</span></label>
        <Textarea
          id="notice-body"
          v-model="draft.body"
          rows="6"
          fluid
          :maxlength="NOTICE_BODY_MAX"
          :disabled="isSubmitting"
          placeholder="시간 · 장소 · 준비물처럼 꼭 알아야 할 내용을 적어 주세요."
        />
      </div>

      <label class="pin">
        <Checkbox
          v-model="draft.isPinned"
          binary
          input-id="notice-pinned"
          :disabled="isSubmitting"
        />
        <span>맨 위에 고정 <span class="sub">(메인 화면에 먼저 보여요)</span></span>
      </label>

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
        <Button type="submit" :label="isNew ? '올리기' : '저장'" :loading="isSubmitting" />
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

.field {
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.field label {
  font-weight: 500;
}

.sub,
.scope {
  color: var(--color-text-sub);
  font-weight: 400;
}

.pin {
  display: flex;
  align-items: center;
  gap: 8px;
  cursor: pointer;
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
