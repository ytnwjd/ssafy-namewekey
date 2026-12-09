<!-- 공지 관리. 반장은 자기 반 공지를 쓰고 고치며 모든 반 공지는 보기만, 루트는 모두 다룬다. 지우지 않고 내린다. -->
<script setup>
import { Pin } from '@lucide/vue'
import Button from 'primevue/button'
import Paginator from 'primevue/paginator'
import { useToast } from 'primevue/usetoast'
import { onMounted, ref, watch } from 'vue'

import { createNotice, fetchAdminNotices, updateNotice } from '@/api/admin'
import { fetchClasses } from '@/api/classes'
import AdminClassSelect from '@/components/admin/AdminClassSelect.vue'
import AdminTabs from '@/components/admin/AdminTabs.vue'
import NoticeEditDialog from '@/components/admin/NoticeEditDialog.vue'
import BaseBadge from '@/components/common/BaseBadge.vue'
import { useAuthStore } from '@/stores/auth'
import { formatDateTime, formatRelative } from '@/utils/date'
import { canEditNotice, NOTICE_TABS, noticeScope } from '@/utils/noticeAdmin'

/** 한 페이지의 줄 수. 서버 기본값과 같다. */
const PAGE_SIZE = 20

const auth = useAuthStore()
const toast = useToast()

const items = ref([])
const count = ref(0)
const page = ref(1)
const isActive = ref(true)
const classId = ref(null)
const isLoading = ref(false)
const error = ref(null)

const classes = ref([])
// 편집 창. undefined면 닫힘, null이면 새 공지, 객체면 그 공지 고치기
const editing = ref(undefined)
const isSubmitting = ref(false)
const dialogError = ref('')
// 고정 · 내리기 버튼을 누른 공지 id (두 번 누르기 방지)
const busyId = ref(null)

let lastRequest = 0

async function load() {
  const request = ++lastRequest

  isLoading.value = true
  error.value = null

  try {
    const data = await fetchAdminNotices({
      isActive: isActive.value,
      classId: classId.value,
      page: page.value,
    })

    if (request !== lastRequest) {
      return
    }

    items.value = data.results
    count.value = data.count
  } catch (failure) {
    if (request !== lastRequest) {
      return
    }

    // 마지막 페이지의 공지를 모두 내리면 그 페이지가 없어진다.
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

// 탭 · 반을 바꾸면 첫 페이지부터 본다
watch([isActive, classId], () => goToPage(1))

function openEditor(notice = null) {
  editing.value = notice
  dialogError.value = ''
}

function closeEditor() {
  editing.value = undefined
}

async function handleSave(payload) {
  if (isSubmitting.value) {
    return
  }

  isSubmitting.value = true
  dialogError.value = ''

  try {
    if (editing.value) {
      await updateNotice(editing.value.id, payload)
      toast.add({ severity: 'success', summary: '공지를 고쳤어요.', life: 3000 })
    } else {
      await createNotice(payload)
      toast.add({ severity: 'success', summary: '공지를 올렸어요.', life: 3000 })
    }

    closeEditor()
    await load()
  } catch (failure) {
    dialogError.value = failure.details?.title?.[0] ?? failure.message
  } finally {
    isSubmitting.value = false
  }
}

/** 고정 · 내리기처럼 값 하나만 바꾼다. */
async function toggle(notice, changes, message) {
  if (busyId.value !== null) {
    return
  }

  busyId.value = notice.id

  try {
    await updateNotice(notice.id, changes)
    toast.add({ severity: 'success', summary: message, life: 3000 })
  } catch (failure) {
    toast.add({ severity: 'error', summary: failure.message, life: 5000 })
  } finally {
    busyId.value = null
  }

  await load()
}

async function loadClasses() {
  try {
    classes.value = await fetchClasses()
  } catch (failure) {
    console.error(failure)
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
      <div>
        <h1>공지</h1>
        <p>메인 화면 맨 위에 보여요. 지우지 않고 내리면 사용자 화면에서만 사라져요.</p>
      </div>
      <Button label="공지 쓰기" @click="openEditor()" />
    </div>

    <div class="toolbar">
      <div class="filters" role="group" aria-label="공지 상태">
        <button
          v-for="tab in NOTICE_TABS"
          :key="String(tab.value)"
          type="button"
          class="filter"
          :aria-pressed="isActive === tab.value"
          @click="isActive = tab.value"
        >
          {{ tab.label }}
        </button>
      </div>
      <AdminClassSelect v-model="classId" />
    </div>

    <p v-if="!error" class="count" role="status">
      {{ isLoading ? '불러오는 중이에요.' : `공지 ${count}개` }}
    </p>

    <div v-if="error" class="message" role="alert">
      <p>{{ error.message }}</p>
      <Button label="다시 시도" @click="load" />
    </div>

    <div v-else-if="!items.length && !isLoading" class="message">
      <p>{{ isActive === false ? '내린 공지가 없어요.' : '올린 공지가 없어요.' }}</p>
    </div>

    <ul v-else-if="items.length" class="list" :aria-busy="isLoading">
      <li v-for="item in items" :key="item.id" class="item" :class="{ 'is-off': !item.isActive }">
        <div class="item-top">
          <BaseBadge :variant="item.class ? 'neutral' : 'green'">{{ noticeScope(item) }}</BaseBadge>
          <span v-if="item.isPinned" class="pinned">
            <Pin :size="14" aria-hidden="true" />
            고정
          </span>
          <BaseBadge v-if="!item.isActive">내림</BaseBadge>
        </div>
        <p class="title">{{ item.title }}</p>
        <p v-if="item.body" class="body">{{ item.body }}</p>
        <p class="meta">
          {{ item.author?.name ?? '탈퇴한 사용자' }} ·
          <time :datetime="item.updatedAt" :title="formatDateTime(item.updatedAt)">
            {{ formatRelative(item.updatedAt) }}
          </time>
        </p>

        <div v-if="canEditNotice(item, auth.user)" class="actions">
          <Button
            label="고치기"
            size="small"
            severity="secondary"
            variant="outlined"
            :aria-label="`${item.title} 고치기`"
            @click="openEditor(item)"
          />
          <Button
            v-if="item.isActive"
            :label="item.isPinned ? '고정 풀기' : '고정'"
            size="small"
            severity="secondary"
            variant="outlined"
            :disabled="busyId !== null"
            @click="
              toggle(
                item,
                { isPinned: !item.isPinned },
                item.isPinned ? '고정을 풀었어요.' : '맨 위에 고정했어요.',
              )
            "
          />
          <Button
            :label="item.isActive ? '내리기' : '다시 올리기'"
            size="small"
            :severity="item.isActive ? 'danger' : 'secondary'"
            variant="outlined"
            :disabled="busyId !== null"
            @click="
              toggle(
                item,
                { isActive: !item.isActive },
                item.isActive ? '공지를 내렸어요.' : '공지를 다시 올렸어요.',
              )
            "
          />
        </div>
        <p v-else class="meta">모든 반 공지는 루트만 고칠 수 있어요.</p>
      </li>
    </ul>

    <Paginator
      v-if="count > PAGE_SIZE"
      :first="(page - 1) * PAGE_SIZE"
      :rows="PAGE_SIZE"
      :total-records="count"
      @page="goToPage($event.page + 1)"
    />

    <NoticeEditDialog
      v-if="editing !== undefined"
      :notice="editing"
      :classes="classes"
      :is-submitting="isSubmitting"
      :error="dialogError"
      @save="handleSave"
      @close="closeEditor"
    />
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

.heading {
  display: flex;
  flex-wrap: wrap;
  align-items: flex-end;
  justify-content: space-between;
  gap: 16px;
}

.heading p,
.count,
.meta {
  color: var(--color-text-sub);
}

.toolbar {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}

.filters {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}

.filter {
  padding: 6px 14px;
  border: 1px solid var(--color-border);
  border-radius: var(--radius-pill);
  background: var(--color-card);
  color: var(--color-text);
  font: inherit;
  cursor: pointer;
}

.filter[aria-pressed='true'] {
  border-color: var(--color-primary-strong);
  background: var(--color-surface-green);
  color: var(--color-primary-strong);
  font-weight: 700;
}

.filter:focus-visible {
  outline: 2px solid var(--color-primary-strong);
  outline-offset: 2px;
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

.list {
  display: flex;
  flex-direction: column;
  gap: 12px;
  margin: 0;
  padding: 0;
  list-style: none;
}

.list[aria-busy='true'] {
  opacity: 0.5;
}

.item {
  display: flex;
  flex-direction: column;
  gap: 8px;
  padding: 16px 20px;
  border: 1px solid var(--color-border);
  border-radius: var(--radius-card);
  background: var(--color-card);
}

.item.is-off .title,
.item.is-off .body {
  color: var(--color-text-sub);
}

.item-top {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
}

.pinned {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  color: var(--color-primary-strong);
  font-weight: 700;
}

.title {
  font-size: 16px;
  line-height: 24px;
  font-weight: 700;
  overflow-wrap: anywhere;
}

.body {
  display: -webkit-box;
  overflow: hidden;
  -webkit-line-clamp: 3;
  -webkit-box-orient: vertical;
  white-space: pre-line;
  overflow-wrap: anywhere;
}

.meta {
  font-size: 13px;
}

.actions {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}
</style>
