<!-- 섹션 편집기. 제목 · Markdown 본문(미리보기) · 편집 요약 · 편집 권한(주인만)을 고쳐 저장한다. -->
<script setup>
import { MdEditor, MdPreview } from 'md-editor-v3'
import 'md-editor-v3/lib/style.css'
import Button from 'primevue/button'
import InputText from 'primevue/inputtext'
import Select from 'primevue/select'
import { computed, onBeforeUnmount, ref, watch } from 'vue'

import { updateWikiSection } from '@/api/wiki'
import {
  BODY_MAX,
  createDraft,
  EDIT_SCOPE_OPTIONS,
  HEADING_MAX,
  headingError,
  isDraftDirty,
  keepMineOver,
  SUMMARY_MAX,
  toSectionPayload,
} from '@/utils/wiki'

const props = defineProps({
  documentId: { type: Number, required: true },
  section: { type: Object, required: true },
  /** 개인 위키 주인이면 편집 권한을 바꿀 수 있다 */
  canChangeScope: { type: Boolean, default: false },
})

const emit = defineEmits(['saved', 'cancel', 'refreshed', 'dirty'])

// 본문에서 쓸 도구만 남긴다. 이미지 업로드 · 수식 · 다이어그램은 아직 쓰지 않는다
const TOOLBARS = [
  'bold',
  'italic',
  'strikeThrough',
  '-',
  'title',
  'quote',
  'unorderedList',
  'orderedList',
  'task',
  '-',
  'codeRow',
  'code',
  'link',
  'table',
  '-',
  'revoke',
  'next',
  '=',
  'preview',
]

const draft = ref(createDraft(props.section))
const isSaving = ref(false)
const showErrors = ref(false)
const error = ref('')
// 저장하려는데 다른 사람이 먼저 고친 경우의 최신 섹션
const conflict = ref(null)

const headingMessage = computed(() => (showErrors.value ? headingError(draft.value.heading) : ''))
const isDirty = computed(() => isDraftDirty(draft.value, props.section))

// 문서 화면이 다른 섹션으로 옮기거나 페이지를 떠날 때 확인할지 정하도록 알린다
watch(isDirty, (dirty) => emit('dirty', dirty), { immediate: true })
onBeforeUnmount(() => emit('dirty', false))

watch(
  () => draft.value.body,
  () => {
    error.value = ''
  },
)

/** 저장 요청 중에는 입력을 막아 응답이 온 뒤 사라지는 내용이 없게 한다. */
async function save() {
  if (isSaving.value) {
    return
  }

  showErrors.value = true
  error.value = ''

  if (headingError(draft.value.heading)) {
    return
  }

  if (!isDirty.value) {
    emit('cancel')
    return
  }

  isSaving.value = true

  try {
    const payload = toSectionPayload(draft.value, { canChangeScope: props.canChangeScope })
    const saved = await updateWikiSection(props.documentId, props.section.id, payload)

    emit('saved', saved)
  } catch (failure) {
    if (failure.code === 'WIKI_EDIT_CONFLICT' && failure.details?.section) {
      conflict.value = failure.details.section
    } else if (failure.status === 403) {
      // 권한이 바뀌었거나 섹션이 숨겨졌다. 화면을 최신으로 바꾸도록 알린다
      error.value = failure.message
      emit('refreshed')
    } else {
      const fields = failure.details ?? {}
      error.value =
        fields.heading?.[0] ?? fields.body?.[0] ?? fields.summary?.[0] ?? failure.message
    }
  } finally {
    isSaving.value = false
  }
}

/** 내가 쓴 내용을 유지하고 최신 version 위에 다시 저장할 수 있게 한다. */
function keepMine() {
  draft.value = keepMineOver(draft.value, conflict.value)
  emit('refreshed', conflict.value)
  conflict.value = null
}

/** 내가 쓴 내용을 버리고 최신 내용에서 다시 시작한다. */
function takeLatest() {
  const latest = conflict.value

  emit('refreshed', latest)
  draft.value = createDraft(latest)
  conflict.value = null
}

function cancel() {
  if (isDirty.value && !window.confirm('저장하지 않은 내용이 사라져요. 편집을 그만둘까요?')) {
    return
  }

  emit('cancel')
}
</script>

<template>
  <form class="editor" @submit.prevent="save">
    <div class="row">
      <label class="field heading-field">
        <span class="label">섹션 제목</span>
        <InputText
          v-model="draft.heading"
          :disabled="isSaving"
          :maxlength="HEADING_MAX"
          :invalid="Boolean(headingMessage)"
          aria-describedby="heading-error"
        />
        <span v-if="headingMessage" id="heading-error" class="field-error">
          {{ headingMessage }}
        </span>
      </label>

      <label v-if="canChangeScope" class="field scope-field">
        <span class="label">누가 고칠 수 있나요</span>
        <Select
          v-model="draft.editScope"
          :disabled="isSaving"
          :options="EDIT_SCOPE_OPTIONS"
          option-label="label"
          option-value="value"
        />
      </label>
    </div>

    <MdEditor
      v-model="draft.body"
      :id="`wiki-editor-${section.id}`"
      class="md"
      language="en-US"
      :toolbars="TOOLBARS"
      :footers="['markdownTotal']"
      :max-length="BODY_MAX"
      :disabled="isSaving"
      :preview="true"
      no-mermaid
      no-katex
      no-highlight
      no-upload-img
      placeholder="Markdown으로 쓸 수 있어요."
    />

    <label class="field">
      <span class="label">편집 요약 (선택)</span>
      <InputText
        v-model="draft.summary"
        :disabled="isSaving"
        :maxlength="SUMMARY_MAX"
        placeholder="무엇을 고쳤는지 짧게 남겨 주세요. 예: 면접 후기 추가"
      />
    </label>

    <div v-if="conflict" class="conflict" role="alert">
      <p class="conflict-title">
        그사이 {{ conflict.version }}번째 버전으로 바뀌었어요. 최신 내용을 확인해 주세요.
      </p>
      <MdPreview
        :id="`wiki-conflict-${section.id}`"
        class="conflict-body"
        :model-value="conflict.body ?? ''"
        language="en-US"
        no-mermaid
        no-katex
        no-echarts
        no-highlight
        no-img-zoom-in
      />
      <div class="actions">
        <Button label="최신 내용으로 다시 쓰기" severity="secondary" outlined @click="takeLatest" />
        <Button label="내 내용 유지하기" @click="keepMine" />
      </div>
    </div>

    <p v-if="error" class="error" role="alert">{{ error }}</p>

    <div class="actions">
      <Button label="취소" severity="secondary" text :disabled="isSaving" @click="cancel" />
      <Button type="submit" label="저장" :loading="isSaving" :disabled="Boolean(conflict)" />
    </div>
  </form>
</template>

<style scoped>
.editor {
  display: flex;
  flex-direction: column;
  gap: 12px;
  padding: 16px;
  border: 1px solid var(--color-primary-light);
  border-radius: var(--radius-card);
  background: var(--color-card);
}

.row {
  display: flex;
  flex-wrap: wrap;
  gap: 12px;
}

.field {
  display: flex;
  flex-direction: column;
  gap: 4px;
}

.heading-field {
  flex: 1;
  min-width: 200px;
}

.scope-field {
  width: 180px;
}

.label {
  color: var(--color-text-sub);
  font-size: 13px;
  font-weight: 500;
}

.field-error,
.error {
  margin: 0;
  color: var(--color-danger);
  font-size: 13px;
}

.md {
  height: 420px;
  border-radius: var(--radius-control);
}

.conflict {
  display: flex;
  flex-direction: column;
  gap: 8px;
  padding: 12px;
  border-radius: var(--radius-control);
  background: var(--color-surface-peach);
}

.conflict-title {
  margin: 0;
  font-weight: 600;
}

.conflict-body {
  max-height: 200px;
  overflow: auto;
  border-radius: var(--radius-control);
}

.actions {
  display: flex;
  justify-content: flex-end;
  gap: 8px;
}
</style>
