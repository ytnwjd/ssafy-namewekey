<!-- 베타 피드백 관리. 루트만 본다. 새로 온 것부터 확인하고 처리 상태 · 메모를 남긴다. -->
<script setup>
import Button from 'primevue/button'
import Paginator from 'primevue/paginator'
import Select from 'primevue/select'
import { useToast } from 'primevue/usetoast'
import { computed, onMounted, ref } from 'vue'

import { fetchClasses } from '@/api/classes'
import AdminTabs from '@/components/admin/AdminTabs.vue'
import FeedbackHandleDialog from '@/components/admin/FeedbackHandleDialog.vue'
import { PAGE_SIZE, useFeedbackAdmin } from '@/composables/useFeedbackAdmin'
import { formatDateTime, formatRelative } from '@/utils/date'
import { categoryLabel, splitContent, STATUS_TABS, statusLabel } from '@/utils/feedbackAdmin'

const toast = useToast()
const { items, count, page, status, classId, isLoading, error, ...feedbacks } = useFeedbackAdmin()

const classes = ref([])
const target = ref(null)
const isSubmitting = ref(false)
const dialogError = ref('')

const classOptions = computed(() => [{ id: null, name: '전체 반' }, ...classes.value])
const currentTab = computed(() => STATUS_TABS.find((tab) => tab.value === status.value))

async function loadClasses() {
  try {
    classes.value = await fetchClasses()
  } catch (failure) {
    console.error(failure)
    toast.add({ severity: 'error', summary: '반 목록을 불러오지 못했어요.', life: 5000 })
  }
}

function openDialog(item) {
  target.value = item
  dialogError.value = ''
}

function closeDialog() {
  target.value = null
}

async function handleSave(changes) {
  // 두 번 눌러도 한 번만 보낸다. 버튼 잠금은 화면을 다시 그린 뒤에야 걸린다.
  if (isSubmitting.value) {
    return
  }

  isSubmitting.value = true
  dialogError.value = ''

  try {
    await feedbacks.update(target.value.id, changes)

    toast.add({ severity: 'success', summary: '피드백 처리를 저장했어요.', life: 3000 })
    closeDialog()
  } catch (failure) {
    if (failure.status === 404) {
      toast.add({ severity: 'warn', summary: failure.message, life: 5000 })
      closeDialog()
    } else {
      dialogError.value = failure.details?.adminMemo?.[0] ?? failure.message
    }
  } finally {
    isSubmitting.value = false
  }
}

onMounted(() => {
  feedbacks.load()
  loadClasses()
})
</script>

<template>
  <section class="page">
    <AdminTabs />

    <div class="heading">
      <div>
        <h1>피드백</h1>
        <p>새로 온 피드백을 확인하고 처리 상태를 남기세요.</p>
      </div>
      <Select
        :model-value="classId"
        :options="classOptions"
        option-label="name"
        option-value="id"
        placeholder="전체 반"
        aria-label="보는 범위"
        @update:model-value="feedbacks.selectClass"
      />
    </div>

    <div class="filters" role="group" aria-label="처리 상태">
      <button
        v-for="tab in STATUS_TABS"
        :key="tab.label"
        type="button"
        class="filter"
        :aria-pressed="status === tab.value"
        @click="feedbacks.selectStatus(tab.value)"
      >
        {{ tab.label }}
      </button>
    </div>

    <p v-if="!error" class="count" role="status">
      {{ isLoading ? '불러오는 중이에요.' : `${currentTab.label} ${count}건` }}
    </p>

    <div v-if="error" class="message" role="alert">
      <p>{{ error.message }}</p>
      <Button label="다시 시도" @click="feedbacks.load" />
    </div>

    <div v-else-if="!items.length && !isLoading" class="message">
      <p>{{ status === 'new' ? '새로 온 피드백이 없어요.' : '피드백이 없어요.' }}</p>
    </div>

    <ul v-else-if="items.length" class="list" :aria-busy="isLoading">
      <li v-for="item in items" :key="item.id" class="item">
        <div class="item-head">
          <span class="badge" :class="`is-${item.category}`">{{
            categoryLabel(item.category)
          }}</span>
          <span class="badge" :class="`is-${item.status}`">{{ statusLabel(item.status) }}</span>
          <span v-if="item.hasScreenshot" class="sub">스크린샷 있음</span>
          <time class="sub time" :datetime="item.createdAt" :title="formatDateTime(item.createdAt)">
            {{ formatRelative(item.createdAt) }}
          </time>
        </div>
        <p class="content">{{ splitContent(item.content).body }}</p>
        <p class="sub">
          {{ item.user?.name ?? '탈퇴한 사용자' }} · {{ item.class?.name ?? '반 없음' }}
          <template v-if="item.pagePath"> · {{ item.pagePath }}</template>
        </p>
        <p v-if="item.adminMemo" class="memo">메모: {{ item.adminMemo }}</p>
        <Button
          class="handle"
          label="처리"
          size="small"
          variant="outlined"
          :aria-label="`${categoryLabel(item.category)} 피드백 처리`"
          @click="openDialog(item)"
        />
      </li>
    </ul>

    <Paginator
      v-if="count > PAGE_SIZE"
      :first="(page - 1) * PAGE_SIZE"
      :rows="PAGE_SIZE"
      :total-records="count"
      @page="feedbacks.goToPage($event.page + 1)"
    />

    <FeedbackHandleDialog
      v-if="target"
      :feedback="target"
      :is-submitting="isSubmitting"
      :error="dialogError"
      @save="handleSave"
      @close="closeDialog"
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

.heading {
  display: flex;
  flex-wrap: wrap;
  align-items: flex-end;
  justify-content: space-between;
  gap: 16px;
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
.sub {
  color: var(--color-text-sub);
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

.message,
.item {
  border: 1px solid var(--color-border);
  border-radius: var(--radius-card);
  background: var(--color-card);
}

.message {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 16px;
  padding: 48px 16px;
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

.item {
  display: flex;
  flex-direction: column;
  gap: 8px;
  padding: 16px;
}

.item-head {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
}

.time {
  margin-left: auto;
}

.badge {
  padding: 2px 10px;
  border-radius: var(--radius-pill);
  background: var(--p-surface-100);
  color: var(--color-text-sub);
  font-size: 12px;
  font-weight: 500;
}

.badge.is-bug {
  background: var(--color-surface-peach);
  color: var(--color-accent-strong);
}

.badge.is-new {
  background: var(--color-surface-green);
  color: var(--color-primary-strong);
}

.content {
  display: -webkit-box;
  overflow: hidden;
  -webkit-box-orient: vertical;
  -webkit-line-clamp: 3;
  line-clamp: 3;
  white-space: pre-wrap;
  overflow-wrap: anywhere;
}

.sub,
.memo {
  overflow-wrap: anywhere;
}

.handle {
  align-self: flex-start;
}
</style>
