<!-- 자료 작성 · 수정. 종류 · 제목 · Markdown 본문 · 태그를 쓰고 게시하거나 임시 저장한다. -->
<script setup>
import { MdEditor } from 'md-editor-v3'
import 'md-editor-v3/lib/style.css'
import Button from 'primevue/button'
import InputText from 'primevue/inputtext'
import Select from 'primevue/select'
import { useToast } from 'primevue/usetoast'
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import { onBeforeRouteLeave, RouterLink, useRoute, useRouter } from 'vue-router'

import { createPost, fetchPost, updatePost } from '@/api/posts'
import BaseTag from '@/components/common/BaseTag.vue'
import { useAuthStore } from '@/stores/auth'
import {
  addTag,
  BODY_MAX,
  CATEGORY_OPTIONS,
  createPostDraft,
  isPostDraftDirty,
  TAG_MAX,
  TAGS_FULL_MESSAGE,
  TAGS_MAX,
  TITLE_MAX,
  toPostPatch,
  toPostPayload,
  validatePostDraft,
} from '@/utils/posts'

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

const route = useRoute()
const router = useRouter()
const toast = useToast()
const auth = useAuthStore()

const post = ref(null)
const draft = ref(createPostDraft())
const original = ref(createPostDraft())
const tagInput = ref('')
const isLoading = ref(false)
const loadError = ref(null)
const isSaving = ref(false)
const showErrors = ref(false)
const serverErrors = ref({})
const saveError = ref('')

let controller = null

const isNew = computed(() => !route.params.id)
// 루트처럼 반이 없으면 글을 올릴 곳이 없다
const hasClassroom = computed(() => Boolean(auth.user?.class))
// 새 글이나 아직 게시하지 않은 글만 임시 저장할 수 있다
const canSaveDraft = computed(() => isNew.value || post.value?.status === 'draft')
const isPublished = computed(() => post.value?.status === 'published')
const errors = computed(() => (showErrors.value ? validatePostDraft(draft.value) : {}))
const fieldError = (field) => errors.value[field] ?? serverErrors.value[field]?.[0] ?? ''

function reset(value = null) {
  post.value = value
  draft.value = createPostDraft(value)
  original.value = createPostDraft(value)
  tagInput.value = ''
  showErrors.value = false
  serverErrors.value = {}
  saveError.value = ''
}

async function load(id) {
  controller?.abort()
  controller = new AbortController()
  const { signal } = controller

  isLoading.value = true
  loadError.value = null

  try {
    const value = await fetchPost(id, { signal })
    if (!value.canEdit) {
      loadError.value = { message: '작성자만 고칠 수 있어요.' }
      return
    }
    reset(value)
  } catch (failure) {
    if (!signal.aborted) {
      loadError.value = failure
    }
  } finally {
    if (!signal.aborted) {
      isLoading.value = false
    }
  }
}

function commitTag() {
  if (draft.value.tags.length >= TAGS_MAX) {
    return
  }
  draft.value.tags = addTag(draft.value.tags, tagInput.value)
  tagInput.value = ''
}

function onTagKeydown(event) {
  // 한글 입력 중 Enter는 글자 확정이라 무시한다
  if (event.isComposing) {
    return
  }
  if (event.key === 'Enter' || event.key === ',') {
    event.preventDefault()
    commitTag()
  } else if (event.key === 'Backspace' && !tagInput.value && draft.value.tags.length) {
    draft.value.tags = draft.value.tags.slice(0, -1)
  }
}

function removeTag(tag) {
  draft.value.tags = draft.value.tags.filter((item) => item !== tag)
}

async function save(status) {
  if (isSaving.value) {
    return
  }

  showErrors.value = true
  serverErrors.value = {}
  saveError.value = ''

  // 입력칸에 남은 태그도 같이 저장한다. 이미 꽉 찼으면 말없이 버리지 않고 알린다
  if (tagInput.value.trim()) {
    if (draft.value.tags.length >= TAGS_MAX) {
      serverErrors.value = { tags: [TAGS_FULL_MESSAGE] }
      return
    }
    commitTag()
  }

  if (Object.keys(validatePostDraft(draft.value)).length) {
    return
  }

  isSaving.value = true

  try {
    // 수정은 바꾼 필드만 보낸다. 다른 화면에서 고친 내용을 옛 값으로 덮지 않게
    const saved = isNew.value
      ? await createPost(toPostPayload(draft.value, status))
      : await updatePost(
          post.value.id,
          toPostPatch(draft.value, original.value, status, post.value.status),
        )

    // 저장한 값을 처음 값으로 삼는다. 이제 바뀐 내용이 없으니 이동할 때 "나갈까요?"를 묻지 않는다
    reset(saved)

    if (status === 'draft') {
      toast.add({ severity: 'success', summary: '임시 저장했어요.', life: 3000 })
      // 새 글이면 주소를 수정 화면으로 바꿔 다음 저장이 같은 글을 고치게 한다
      if (isNew.value) {
        await router.replace({ name: 'post-edit', params: { id: saved.id } })
      }
    } else {
      toast.add({ severity: 'success', summary: '글을 저장했어요.', life: 3000 })
      await router.push({ name: 'post-detail', params: { id: saved.id } })
    }
  } catch (failure) {
    if (failure.code === 'VALIDATION_ERROR') {
      serverErrors.value = failure.details
    }
    saveError.value = failure.message
  } finally {
    isSaving.value = false
  }
}

watch(
  () => route.params.id,
  (id, previousId) => {
    // 임시 저장 직후 주소만 바뀐 경우는 다시 불러오지 않는다
    if (id && post.value?.id === Number(id)) {
      return
    }
    if (id) {
      load(id)
    } else if (previousId !== undefined || !post.value) {
      reset()
    }
  },
  { immediate: true },
)

onBeforeRouteLeave(() => {
  if (!isPostDraftDirty(draft.value, original.value)) {
    return true
  }
  return window.confirm('저장하지 않은 내용이 있어요. 나갈까요?')
})

onBeforeUnmount(() => controller?.abort())
</script>

<template>
  <section class="page">
    <header class="heading">
      <h1>{{ isNew ? '자료 올리기' : '자료 고치기' }}</h1>
      <p>Markdown으로 쓸 수 있어요. 같은 반 친구들만 볼 수 있어요.</p>
    </header>

    <p v-if="isLoading" class="state">불러오는 중이에요.</p>
    <div v-else-if="loadError" class="state" role="alert">
      <p>{{ loadError.status === 404 ? '글이 없거나 볼 수 없어요.' : loadError.message }}</p>
      <RouterLink :to="{ name: 'posts' }">자료 목록으로</RouterLink>
    </div>

    <div v-else-if="isNew && !hasClassroom" class="state" role="alert">
      <p>반이 있는 사용자만 자료를 올릴 수 있어요.</p>
      <RouterLink :to="{ name: 'posts' }">자료 목록으로</RouterLink>
    </div>

    <form v-else class="form" novalidate @submit.prevent="save('published')">
      <div class="row">
        <label class="field category">
          <span class="label">종류</span>
          <Select
            v-model="draft.category"
            :options="CATEGORY_OPTIONS"
            option-label="label"
            option-value="value"
            placeholder="종류 고르기"
            :disabled="isSaving"
            :invalid="Boolean(fieldError('category'))"
            aria-describedby="post-category-error"
          />
          <span id="post-category-error" class="error">{{ fieldError('category') }}</span>
        </label>

        <label class="field title">
          <span class="label">제목</span>
          <InputText
            v-model="draft.title"
            :maxlength="TITLE_MAX"
            placeholder="예: 백준 DP 문제 유형 정리"
            :disabled="isSaving"
            :invalid="Boolean(fieldError('title'))"
            aria-describedby="post-title-error"
          />
          <span id="post-title-error" class="error">{{ fieldError('title') }}</span>
        </label>
      </div>

      <MdEditor
        v-model="draft.body"
        id="post-editor"
        class="md"
        language="en-US"
        :toolbars="TOOLBARS"
        :footers="['markdownTotal']"
        :max-length="BODY_MAX"
        :disabled="isSaving"
        :preview="false"
        no-mermaid
        no-katex
        no-highlight
        no-upload-img
        placeholder="정리한 내용, 후기, 팁을 자유롭게 써 주세요."
      />
      <span class="error">{{ fieldError('body') }}</span>

      <div class="field">
        <label class="label" for="post-tag-input">
          태그 <span class="hint">({{ draft.tags.length }}/{{ TAGS_MAX }}, Enter로 추가)</span>
        </label>
        <div class="tag-box">
          <BaseTag
            v-for="tag in draft.tags"
            :key="tag"
            :label="tag"
            hash
            removable
            @remove="removeTag(tag)"
          />
          <input
            id="post-tag-input"
            v-model="tagInput"
            class="tag-input"
            :maxlength="TAG_MAX"
            :disabled="isSaving || draft.tags.length >= TAGS_MAX"
            :placeholder="draft.tags.length >= TAGS_MAX ? '' : '예: DP'"
            @keydown="onTagKeydown"
            @blur="tagInput.trim() && commitTag()"
          />
        </div>
        <span class="error">{{ fieldError('tags') }}</span>
      </div>

      <p v-if="saveError" class="save-error" role="alert">{{ saveError }}</p>

      <div class="actions">
        <RouterLink
          :to="
            isNew || !isPublished
              ? { name: 'posts' }
              : { name: 'post-detail', params: { id: post.id } }
          "
          class="cancel"
        >
          취소
        </RouterLink>
        <Button
          v-if="canSaveDraft"
          type="button"
          label="임시 저장"
          severity="secondary"
          outlined
          :disabled="isSaving"
          @click="save('draft')"
        />
        <Button type="submit" :label="isPublished ? '저장하기' : '게시하기'" :loading="isSaving" />
      </div>
    </form>
  </section>
</template>

<style scoped>
.page {
  display: flex;
  flex-direction: column;
  gap: 16px;
  max-width: 960px;
  font-size: 14px;
  line-height: 20px;
}

.page p {
  margin: 0;
}

h1 {
  margin: 0 0 4px;
  font-size: 24px;
  line-height: 32px;
  font-weight: 700;
}

.heading p,
.state,
.hint {
  color: var(--color-text-sub);
}

.state {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 8px;
  padding: 48px 0;
}

.form {
  display: flex;
  flex-direction: column;
  gap: 12px;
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

.category {
  flex: 0 0 160px;
}

.title {
  flex: 1 1 320px;
}

.label {
  font-weight: 700;
}

.hint {
  font-weight: 400;
}

.error,
.save-error {
  min-height: 0;
  color: var(--color-danger);
  font-size: 13px;
}

.error:empty {
  display: none;
}

.md {
  height: 480px;
  border-radius: var(--radius-control);
}

.tag-box {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px;
  min-height: 40px;
  padding: 6px 10px;
  border: 1px solid var(--color-border);
  border-radius: var(--radius-control);
  background: var(--color-card);
}

.tag-box:focus-within {
  border-color: var(--color-primary-strong);
}

.tag-input {
  flex: 1 1 120px;
  min-width: 80px;
  border: 0;
  outline: none;
  background: transparent;
  color: var(--color-text);
  font: inherit;
}

.actions {
  display: flex;
  justify-content: flex-end;
  align-items: center;
  gap: 8px;
}

.cancel {
  padding: 8px 12px;
  color: var(--color-text-sub);
  text-decoration: none;
}

.cancel:hover {
  color: var(--color-text);
}
</style>
