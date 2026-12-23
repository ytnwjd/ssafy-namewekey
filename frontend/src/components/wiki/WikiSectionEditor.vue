<!--
  위키 섹션 편집기 (섹션 편집 화면 안). 제목 · 편집 권한 · 본문(마크다운 + 미리보기) · 편집 요약.
  저장 · 취소 버튼은 화면 위쪽에 있어서 이 폼은 id로 제출하고, cancel은 expose로 부른다.
  금칙어 · 편집 충돌 안내는 폼 맨 위에 띄운다.
-->
<script setup>
import { CircleAlert } from '@lucide/vue'
import { MdEditor, MdPreview } from 'md-editor-v3'
import 'md-editor-v3/lib/style.css'
import Button from 'primevue/button'
import InputText from 'primevue/inputtext'
import Select from 'primevue/select'
import { computed, nextTick, onBeforeUnmount, ref, watch } from 'vue'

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
import { bannedLines, bannedNotice, conflictMessage, markBanned } from '@/utils/wikiEdit'

const props = defineProps({
  /** 폼 id. 화면 위쪽 저장 버튼이 form 속성으로 이 폼을 제출한다 */
  formId: { type: String, required: true },
  documentId: { type: Number, required: true },
  section: { type: Object, required: true },
  /** 개인 위키 주인이면 편집 권한을 바꿀 수 있다 */
  canChangeScope: { type: Boolean, default: false },
})

const emit = defineEmits(['saved', 'cancel', 'refreshed', 'dirty', 'saving', 'blocked'])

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
const showLatest = ref(false)
// 저장을 막은 금칙어. 미리보기에서 강조하고, 고쳐서 더는 없으면 안내를 내린다
const bannedWord = ref('')
const editorRef = ref(null)

const headingMessage = computed(() => (showErrors.value ? headingError(draft.value.heading) : ''))
const isDirty = computed(() => isDraftDirty(draft.value, props.section))
const notice = computed(() =>
  bannedWord.value ? bannedNotice(bannedWord.value, draft.value) : null,
)

/** 미리보기 HTML 후처리: 저장을 막은 금칙어를 강조한다. */
function sanitize(html) {
  return bannedWord.value ? markBanned(html, bannedWord.value) : html
}

// 화면이 다른 곳으로 옮길 때 확인할지 · 저장 버튼을 잠글지 정하도록 알린다
watch(isDirty, (dirty) => emit('dirty', dirty), { immediate: true })
watch(isSaving, (saving) => emit('saving', saving))
watch(conflict, (latest) => emit('blocked', Boolean(latest)))
// 섹션을 옮기면 편집기가 새로 만들어진다. 이 편집기의 상태가 다음 섹션의 버튼을 잠그지 않게 되돌린다
onBeforeUnmount(() => {
  emit('dirty', false)
  emit('saving', false)
  emit('blocked', false)
})

// 강조할 단어가 바뀌면 미리보기를 다시 그린다
watch(bannedWord, () => nextTick(() => editorRef.value?.rerender?.()))

watch(
  () => [draft.value.body, draft.value.heading, draft.value.summary],
  ([body, heading, summary]) => {
    error.value = ''
    // 금칙어를 모두 고쳤으면 안내와 강조를 내린다
    if (bannedWord.value && !hasWord([body, heading, summary], bannedWord.value)) {
      bannedWord.value = ''
    }
  },
)

function hasWord(texts, word) {
  return texts.some((text) => bannedLines(text, word).length > 0)
}

/** 저장 요청 중에는 입력을 막아 응답이 온 뒤 사라지는 내용이 없게 한다. */
async function save() {
  if (isSaving.value || conflict.value) {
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
      showLatest.value = false
    } else if (failure.code === 'BANNED_WORD_INCLUDED' && failure.details?.word) {
      bannedWord.value = failure.details.word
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

defineExpose({ cancel: () => emit('cancel') })
</script>

<template>
  <form :id="formId" class="editor" novalidate @submit.prevent="save">
    <div v-if="notice" class="banner is-danger" role="alert">
      <CircleAlert :size="18" aria-hidden="true" />
      <div>
        <p class="banner-title">{{ notice.title }}</p>
        <p class="banner-text">{{ notice.detail }}</p>
      </div>
    </div>

    <div v-if="conflict" class="banner is-conflict" role="alert">
      <div class="conflict-row">
        <p class="banner-text">
          <b>{{ conflictMessage(conflict) }}</b>
          ({{ conflict.version }}번째 버전)
        </p>
        <Button
          :label="showLatest ? '최신 내용 접기' : '최신 내용 보기'"
          size="small"
          severity="secondary"
          outlined
          @click="showLatest = !showLatest"
        />
      </div>
      <MdPreview
        v-if="showLatest"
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
      <div class="conflict-actions">
        <Button
          label="최신 내용으로 다시 쓰기"
          size="small"
          severity="secondary"
          outlined
          @click="takeLatest"
        />
        <Button label="내 내용 유지하기" size="small" @click="keepMine" />
      </div>
    </div>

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

    <div class="field">
      <span class="label">본문 (마크다운 · 오른쪽은 미리보기)</span>
      <MdEditor
        :id="`wiki-editor-${section.id}`"
        ref="editorRef"
        v-model="draft.body"
        class="md"
        language="en-US"
        :toolbars="TOOLBARS"
        :footers="['markdownTotal']"
        :max-length="BODY_MAX"
        :disabled="isSaving"
        :preview="true"
        :sanitize="sanitize"
        no-mermaid
        no-katex
        no-highlight
        no-upload-img
        placeholder="Markdown으로 쓸 수 있어요."
      />
    </div>

    <label class="field">
      <span class="label">편집 요약 (선택)</span>
      <InputText
        v-model="draft.summary"
        :disabled="isSaving"
        :maxlength="SUMMARY_MAX"
        placeholder="무엇을 고쳤는지 짧게 남겨 주세요. 예: 면접 후기 추가"
      />
    </label>

    <p v-if="error" class="error" role="alert">{{ error }}</p>

    <p class="hint">
      모든 편집은 이력에 남고, 부적절한 표현이 있으면 저장되지 않아요. 문서 주인은 원하지 않는
      버전을 숨길 수 있어요.
    </p>
  </form>
</template>

<style scoped>
.editor {
  display: flex;
  flex-direction: column;
  gap: 16px;
  min-width: 0;
}

.banner {
  display: flex;
  flex-direction: column;
  gap: 8px;
  padding: 12px 16px;
  border-radius: var(--radius-control);
}

.banner.is-danger {
  flex-direction: row;
  align-items: flex-start;
  gap: 8px;
  border: 1px solid var(--color-danger);
  background: var(--color-surface-peach);
  color: var(--color-danger);
}

.banner.is-conflict {
  border: 1px solid var(--color-border);
  background: var(--color-card);
}

.banner-title {
  margin: 0;
  font-size: 14px;
  line-height: 20px;
  font-weight: 700;
}

.banner-text {
  margin: 0;
  color: var(--color-text);
  font-size: 13px;
  line-height: 20px;
}

.conflict-row {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}

.conflict-body {
  max-height: 200px;
  overflow: auto;
  border-radius: var(--radius-control);
}

.conflict-actions {
  display: flex;
  justify-content: flex-end;
  gap: 8px;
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
  height: 480px;
  border-radius: var(--radius-control);
}

.md :deep(mark.banned) {
  padding: 0 2px;
  border-radius: 4px;
  background: var(--color-surface-peach);
  color: var(--color-danger);
  text-decoration: underline wavy var(--color-danger);
}

.hint {
  margin: 0;
  color: var(--color-text-sub);
  font-size: 12px;
  line-height: 16px;
}
</style>
