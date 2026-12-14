<!-- 채팅방 관리. 반장은 자기 반 방, 루트는 모든 반 방을 만들고 고치고 닫는다. 지우지 않고 닫으면 메시지는 남고 사용자 목록에서만 빠진다. -->
<script setup>
import Button from 'primevue/button'
import Paginator from 'primevue/paginator'
import { useToast } from 'primevue/usetoast'
import { onMounted, ref, watch } from 'vue'

import { createChatRoom, fetchAdminChatRooms, updateChatRoom } from '@/api/admin'
import { fetchClasses } from '@/api/classes'
import AdminClassSelect from '@/components/admin/AdminClassSelect.vue'
import AdminTabs from '@/components/admin/AdminTabs.vue'
import ChatRoomEditDialog from '@/components/admin/ChatRoomEditDialog.vue'
import BaseBadge from '@/components/common/BaseBadge.vue'
import { useAuthStore } from '@/stores/auth'
import { roomTypeLabel } from '@/utils/chatRoomAdmin'
import { formatDateTime, formatRelative } from '@/utils/date'

/** 한 페이지의 줄 수. 서버 기본값과 같다. */
const PAGE_SIZE = 20

const auth = useAuthStore()
const toast = useToast()

const items = ref([])
const count = ref(0)
const page = ref(1)
const classId = ref(null)
const isLoading = ref(false)
const error = ref(null)

const classes = ref([])
// 반 목록을 못 불러왔으면 만들기 창에서 알리고 다시 불러온다 (루트만)
const classesError = ref('')
const isLoadingClasses = ref(false)
// 편집 창. undefined면 닫힘, null이면 새 방, 객체면 그 방 고치기
const editing = ref(undefined)
const isSubmitting = ref(false)
const dialogError = ref('')
// 닫기 · 다시 열기를 누른 방 id (두 번 누르기 방지)
const busyId = ref(null)

let lastRequest = 0

async function load() {
  const request = ++lastRequest

  isLoading.value = true
  error.value = null

  try {
    const data = await fetchAdminChatRooms({ classId: classId.value, page: page.value })

    // 반을 빠르게 바꾸면 앞 요청이 늦게 올 수 있다. 마지막 요청만 반영한다
    if (request !== lastRequest) {
      return
    }

    items.value = data.results
    count.value = data.count
  } catch (failure) {
    if (request !== lastRequest) {
      return
    }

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

watch(classId, () => goToPage(1))

function openEditor(room = null) {
  editing.value = room
  dialogError.value = ''

  // 처음에 반 목록을 못 불러왔으면 새 방을 만들 때 다시 불러 본다
  if (auth.isRoot && room === null && !classes.value.length) {
    loadClasses()
  }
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
      await updateChatRoom(editing.value.id, payload)
      toast.add({ severity: 'success', summary: '채팅방을 고쳤어요.', life: 3000 })
    } else {
      await createChatRoom(payload)
      toast.add({ severity: 'success', summary: '채팅방을 만들었어요.', life: 3000 })
    }

    closeEditor()
    await load()
  } catch (failure) {
    const details = failure.details ?? {}
    dialogError.value =
      details.name?.[0] ??
      details.description?.[0] ??
      details.classId?.[0] ??
      details.companyId?.[0] ??
      details.roomType?.[0] ??
      failure.message
  } finally {
    isSubmitting.value = false
  }
}

async function toggleArchived(room) {
  if (busyId.value !== null) {
    return
  }

  // 닫으면 참여자 화면에서 방이 사라지므로 한 번 더 묻는다
  if (!room.isArchived && !window.confirm(`'${room.name}' 채팅방을 닫을까요? 메시지는 남아요.`)) {
    return
  }

  busyId.value = room.id

  try {
    await updateChatRoom(room.id, { isArchived: !room.isArchived })
    toast.add({
      severity: 'success',
      summary: room.isArchived ? '채팅방을 다시 열었어요.' : '채팅방을 닫았어요.',
      life: 3000,
    })
  } catch (failure) {
    toast.add({ severity: 'error', summary: failure.message, life: 5000 })
  }

  // 목록을 다시 받을 때까지 잠가 둔다. 그 전에 누르면 바뀌기 전 상태(닫힘 · 열림)로 또 보낸다
  try {
    await load()
  } finally {
    busyId.value = null
  }
}

async function loadClasses() {
  if (isLoadingClasses.value) {
    return
  }

  isLoadingClasses.value = true
  classesError.value = ''

  try {
    classes.value = await fetchClasses()
  } catch (failure) {
    classesError.value = failure.message || '반 목록을 불러오지 못했어요.'
  } finally {
    isLoadingClasses.value = false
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
        <h1>채팅방</h1>
        <p>반마다 채팅방을 만들어요. 닫은 방은 메시지를 읽기만 할 수 있고 목록에서 빠져요.</p>
      </div>
      <Button label="채팅방 만들기" @click="openEditor()" />
    </div>

    <div class="toolbar">
      <AdminClassSelect v-model="classId" />
    </div>

    <p v-if="!error" class="count" role="status">
      {{ isLoading ? '불러오는 중이에요.' : `채팅방 ${count}개` }}
    </p>

    <div v-if="error" class="message" role="alert">
      <p>{{ error.message }}</p>
      <Button label="다시 시도" @click="load" />
    </div>

    <div v-else-if="!items.length && !isLoading" class="message">
      <p>만든 채팅방이 없어요.</p>
    </div>

    <ul v-else-if="items.length" class="list" :aria-busy="isLoading">
      <li v-for="item in items" :key="item.id" class="item" :class="{ 'is-off': item.isArchived }">
        <div class="item-top">
          <BaseBadge :variant="item.roomType === 'all' ? 'green' : 'neutral'">
            {{ roomTypeLabel(item.roomType) }}
          </BaseBadge>
          <BaseBadge v-if="item.isDefault" variant="green">기본 방</BaseBadge>
          <BaseBadge v-if="item.isArchived">닫힘</BaseBadge>
          <span v-if="auth.isRoot" class="meta">{{ item.class.name }}</span>
        </div>
        <p class="title">
          {{ item.name }}
          <span v-if="item.company" class="company">{{ item.company.name }}</span>
        </p>
        <p v-if="item.description" class="body">{{ item.description }}</p>
        <p class="meta">
          참여 {{ item.memberCount }}명 ·
          <template v-if="item.lastMessageAt">
            마지막 메시지
            <time :datetime="item.lastMessageAt" :title="formatDateTime(item.lastMessageAt)">
              {{ formatRelative(item.lastMessageAt) }}
            </time>
          </template>
          <template v-else>아직 메시지가 없어요</template>
        </p>

        <div class="actions">
          <Button
            label="고치기"
            size="small"
            severity="secondary"
            variant="outlined"
            :aria-label="`${item.name} 고치기`"
            :disabled="isLoading || busyId !== null"
            @click="openEditor(item)"
          />
          <Button
            :label="item.isArchived ? '다시 열기' : '닫기'"
            size="small"
            :severity="item.isArchived ? 'secondary' : 'danger'"
            variant="outlined"
            :aria-label="`${item.name} ${item.isArchived ? '다시 열기' : '닫기'}`"
            :disabled="isLoading || busyId !== null"
            @click="toggleArchived(item)"
          />
        </div>
      </li>
    </ul>

    <Paginator
      v-if="count > PAGE_SIZE"
      :first="(page - 1) * PAGE_SIZE"
      :rows="PAGE_SIZE"
      :total-records="count"
      @page="goToPage($event.page + 1)"
    />

    <ChatRoomEditDialog
      v-if="editing !== undefined"
      :room="editing"
      :classes="classes"
      :classes-error="classesError"
      :is-loading-classes="isLoadingClasses"
      :default-class-id="classId"
      :is-submitting="isSubmitting"
      :error="dialogError"
      @save="handleSave"
      @close="closeEditor"
      @reload-classes="loadClasses"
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
.meta,
.company {
  color: var(--color-text-sub);
}

.toolbar {
  display: flex;
  justify-content: flex-end;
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

.title {
  font-size: 16px;
  line-height: 24px;
  font-weight: 700;
  overflow-wrap: anywhere;
}

.company {
  margin-left: 6px;
  font-size: 14px;
  font-weight: 400;
}

.body {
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
