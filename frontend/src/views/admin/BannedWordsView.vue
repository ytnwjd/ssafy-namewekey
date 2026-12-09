<!-- 금칙어 관리. 반장은 자기 반 단어를 추가 · 삭제하고 모든 반 단어는 보기만, 루트는 모두 다룬다. -->
<script setup>
import Button from 'primevue/button'
import Dialog from 'primevue/dialog'
import InputText from 'primevue/inputtext'
import Paginator from 'primevue/paginator'
import Select from 'primevue/select'
import { useToast } from 'primevue/usetoast'
import { computed, onMounted, ref, watch } from 'vue'

import { createBannedWord, deleteBannedWord, fetchBannedWords } from '@/api/admin'
import { fetchClasses } from '@/api/classes'
import AdminTabs from '@/components/admin/AdminTabs.vue'
import BaseBadge from '@/components/common/BaseBadge.vue'
import { useAuthStore } from '@/stores/auth'
import {
  BANNED_WORD_MAX_LENGTH,
  bannedWordScope,
  canDeleteBannedWord,
  normalizeBannedWord,
} from '@/utils/bannedWordAdmin'
import { formatDateTime, formatRelative } from '@/utils/date'

/** 한 페이지의 줄 수. 서버 기본값과 같다. */
const PAGE_SIZE = 20

const auth = useAuthStore()
const toast = useToast()

const items = ref([])
const count = ref(0)
const page = ref(1)
const isLoading = ref(false)
const error = ref(null)

const word = ref('')
const classId = ref(null)
const classes = ref([])
const formError = ref('')
const isAdding = ref(false)

const target = ref(null)
const isDeleting = ref(false)

const scopeOptions = computed(() => [{ id: null, name: '모든 반' }, ...classes.value])
const myClassName = computed(() => auth.user?.class?.name ?? '')

// 입력을 바꾸면 이전 오류는 맞지 않으므로 지운다.
watch(word, () => {
  formError.value = ''
})

let lastRequest = 0

async function load() {
  const request = ++lastRequest

  isLoading.value = true
  error.value = null

  try {
    const data = await fetchBannedWords({ page: page.value })

    if (request !== lastRequest) {
      return
    }

    items.value = data.results
    count.value = data.count
  } catch (failure) {
    if (request !== lastRequest) {
      return
    }

    // 마지막 페이지의 단어를 모두 지우면 그 페이지가 없어진다.
    if (failure.status === 404 && page.value > 1) {
      page.value = 1

      return load()
    }

    items.value = []
    count.value = 0
    error.value = failure
  } finally {
    if (request === lastRequest) {
      isLoading.value = false
    }
  }
}

function goToPage(value) {
  page.value = value

  return load()
}

async function loadClasses() {
  try {
    classes.value = await fetchClasses()
  } catch (failure) {
    console.error(failure)
    toast.add({ severity: 'error', summary: '반 목록을 불러오지 못했어요.', life: 5000 })
  }
}

async function handleAdd() {
  if (isAdding.value) {
    return
  }

  const value = normalizeBannedWord(word.value)

  if (!value) {
    formError.value = '단어를 입력해 주세요.'
    document.getElementById('banned-word')?.focus()

    return
  }

  isAdding.value = true
  formError.value = ''

  try {
    await createBannedWord({ word: value, classId: auth.isRoot ? classId.value : undefined })
    toast.add({ severity: 'success', summary: `금칙어를 추가했어요: ${value}`, life: 3000 })
    word.value = ''
    await goToPage(1)
  } catch (failure) {
    formError.value = failure.details?.word?.[0] ?? failure.message
  } finally {
    isAdding.value = false
  }
}

async function handleDelete() {
  if (isDeleting.value) {
    return
  }

  isDeleting.value = true

  try {
    await deleteBannedWord(target.value.id)
    // 방금 지운 단어의 중복 안내가 남아 있으면 맞지 않으므로 지운다.
    formError.value = ''
    toast.add({
      severity: 'success',
      summary: `금칙어를 지웠어요: ${target.value.word}`,
      life: 3000,
    })
  } catch (failure) {
    // 다른 관리자가 먼저 지웠으면 목록만 새로 고친다.
    if (failure.status !== 404) {
      toast.add({ severity: 'error', summary: failure.message, life: 5000 })
    }
  } finally {
    isDeleting.value = false
    target.value = null
  }

  await load()
}

function handleDialogVisible(visible) {
  if (!visible && !isDeleting.value) {
    target.value = null
  }
}

onMounted(() => {
  load()

  if (auth.isRoot) {
    loadClasses()
  }
})
</script>

<template>
  <section class="page">
    <AdminTabs />

    <div class="heading">
      <h1>금칙어</h1>
      <p>위키 · 자료 · 채팅을 저장할 때 이 단어가 있으면 막아요. 띄어 써도 걸려요.</p>
    </div>

    <form class="add" novalidate @submit.prevent="handleAdd">
      <div class="field">
        <label for="banned-word">추가할 단어</label>
        <InputText
          id="banned-word"
          v-model="word"
          :maxlength="BANNED_WORD_MAX_LENGTH"
          :invalid="Boolean(formError)"
          :aria-describedby="formError ? 'banned-word-error' : undefined"
          placeholder="예: 비속어"
        />
      </div>

      <div class="field">
        <label :for="auth.isRoot ? 'banned-word-scope' : undefined">적용 범위</label>
        <Select
          v-if="auth.isRoot"
          v-model="classId"
          input-id="banned-word-scope"
          :options="scopeOptions"
          option-label="name"
          option-value="id"
          placeholder="모든 반"
        />
        <p v-else class="scope">{{ myClassName }}</p>
      </div>

      <Button type="submit" label="추가" :loading="isAdding" />
      <p v-if="formError" id="banned-word-error" class="error" role="alert">{{ formError }}</p>
    </form>

    <p v-if="!error" class="count" role="status">
      {{ isLoading ? '불러오는 중이에요.' : `금칙어 ${count}개` }}
    </p>

    <div v-if="error" class="message" role="alert">
      <p>{{ error.message }}</p>
      <Button label="다시 시도" @click="load" />
    </div>

    <div v-else-if="!items.length && !isLoading" class="message">
      <p>등록한 금칙어가 없어요.</p>
    </div>

    <div v-else-if="items.length" class="table-wrap" tabindex="0" :aria-busy="isLoading">
      <table>
        <caption>
          금칙어 목록
        </caption>
        <thead>
          <tr>
            <th scope="col">단어</th>
            <th scope="col">적용 범위</th>
            <th scope="col">등록한 사람</th>
            <th scope="col">등록</th>
            <th scope="col">처리</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="item in items" :key="item.id">
            <td class="word">
              {{ item.word }}
              <span v-if="!item.isActive" class="sub">(꺼짐)</span>
            </td>
            <td>
              <BaseBadge :variant="item.class ? 'neutral' : 'green'">
                {{ bannedWordScope(item) }}
              </BaseBadge>
            </td>
            <td class="sub">{{ item.createdBy?.name ?? '탈퇴한 사용자' }}</td>
            <td class="sub">
              <time :datetime="item.createdAt" :title="formatDateTime(item.createdAt)">
                {{ formatRelative(item.createdAt) }}
              </time>
            </td>
            <td>
              <Button
                v-if="canDeleteBannedWord(item, auth.user)"
                label="삭제"
                size="small"
                severity="danger"
                variant="outlined"
                :aria-label="`${item.word} 삭제`"
                @click="target = item"
              />
              <span v-else class="sub">루트만</span>
            </td>
          </tr>
        </tbody>
      </table>
    </div>

    <Paginator
      v-if="count > PAGE_SIZE"
      :first="(page - 1) * PAGE_SIZE"
      :rows="PAGE_SIZE"
      :total-records="count"
      @page="goToPage($event.page + 1)"
    />

    <Dialog
      :visible="Boolean(target)"
      modal
      header="금칙어를 지울까요?"
      :draggable="false"
      :closable="!isDeleting"
      :style="{ width: '420px', maxWidth: 'calc(100vw - 32px)' }"
      @update:visible="handleDialogVisible"
    >
      <p v-if="target" class="dialog-text">
        {{ target.word }} ({{ bannedWordScope(target) }}) · 지우면 이 단어를 바로 다시 쓸 수 있어요.
      </p>
      <template #footer>
        <Button
          label="취소"
          severity="secondary"
          variant="outlined"
          :disabled="isDeleting"
          @click="target = null"
        />
        <Button label="삭제" severity="danger" :loading="isDeleting" @click="handleDelete" />
      </template>
    </Dialog>
  </section>
</template>

<style scoped>
.page {
  display: flex;
  flex-direction: column;
  gap: 16px;
  font-size: 14px;
  line-height: 20px;
}

h1 {
  margin: 0 0 4px;
  font-size: 24px;
  line-height: 32px;
  font-weight: 700;
}

.page p {
  margin: 0;
}

.heading p,
.count,
.sub,
.scope {
  color: var(--color-text-sub);
}

.add {
  display: flex;
  flex-wrap: wrap;
  align-items: flex-end;
  gap: 12px;
  padding: 16px;
  border: 1px solid var(--color-border);
  border-radius: var(--radius-card);
  background: var(--color-card);
}

.field {
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.field label {
  font-weight: 500;
}

.scope {
  padding: 8px 0;
}

.add .error {
  flex-basis: 100%;
}

.error {
  color: var(--color-danger);
}

.message {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 16px;
  padding: 48px 16px;
  border: 1px solid var(--color-border);
  border-radius: var(--radius-card);
  background: var(--color-card);
  text-align: center;
}

.table-wrap {
  overflow-x: auto;
  border: 1px solid var(--color-border);
  border-radius: var(--radius-card);
  background: var(--color-card);
}

.table-wrap:focus-visible {
  outline: 2px solid var(--color-primary-strong);
}

table {
  width: 100%;
  min-width: 640px;
  border-collapse: collapse;
}

caption {
  position: absolute;
  width: 1px;
  height: 1px;
  overflow: hidden;
  clip-path: inset(50%);
}

th,
td {
  padding: 12px 16px;
  text-align: left;
  white-space: nowrap;
}

th {
  background: var(--p-surface-100);
  color: var(--color-text-sub);
  font-weight: 500;
}

td {
  border-top: 1px solid var(--color-border);
}

.word {
  font-weight: 700;
}

.dialog-text {
  margin: 0;
}
</style>
