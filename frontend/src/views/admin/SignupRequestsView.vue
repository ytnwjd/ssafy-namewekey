<!-- 가입 승인 대기 목록. 반장은 자기 반, 루트는 모든 반을 본다. -->
<script setup>
import Button from 'primevue/button'
import Paginator from 'primevue/paginator'
import Select from 'primevue/select'
import { useToast } from 'primevue/usetoast'
import { computed, onMounted, ref } from 'vue'

import { fetchClasses } from '@/api/classes'
import AdminTabs from '@/components/admin/AdminTabs.vue'
import SignupDecisionDialog from '@/components/admin/SignupDecisionDialog.vue'
import { PAGE_SIZE, useSignupRequests } from '@/composables/useSignupRequests'
import { useAuthStore } from '@/stores/auth'
import { formatDateTime, formatRelative } from '@/utils/date'

const auth = useAuthStore()
const toast = useToast()
const { items, count, page, classId, isLoading, error, ...requests } = useSignupRequests()

const classes = ref([])
const target = ref(null)
const isReject = ref(false)
const isSubmitting = ref(false)
const dialogError = ref('')

const classOptions = computed(() => [{ id: null, name: '전체 반' }, ...classes.value])

async function loadClasses() {
  try {
    classes.value = await fetchClasses()
  } catch (failure) {
    console.error(failure)
    toast.add({ severity: 'error', summary: '반 목록을 불러오지 못했어요.', life: 5000 })
  }
}

function openDialog(item, reject) {
  target.value = item
  isReject.value = reject
  dialogError.value = ''
}

function closeDialog() {
  target.value = null
}

async function handleConfirm(reason) {
  // 두 번 눌러도 한 번만 보낸다. 버튼 잠금은 화면을 다시 그린 뒤에야 걸린다.
  if (isSubmitting.value) {
    return
  }

  const { id, name } = target.value

  isSubmitting.value = true
  dialogError.value = ''

  try {
    if (isReject.value) {
      await requests.reject(id, reason)
    } else {
      await requests.approve(id)
    }

    toast.add({
      severity: 'success',
      summary: `${name} 님의 가입을 ${isReject.value ? '거절' : '승인'}했어요.`,
      life: 3000,
    })

    closeDialog()
  } catch (failure) {
    if (failure.status === 404 || failure.status === 409) {
      toast.add({ severity: 'warn', summary: failure.message, life: 5000 })
      closeDialog()
    } else {
      dialogError.value = failure.details?.rejectedReason?.[0] ?? failure.message
    }
  } finally {
    isSubmitting.value = false
  }
}

onMounted(() => {
  requests.load()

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
        <h1>가입 승인</h1>
        <p>반 명단과 비교해 승인하세요.</p>
      </div>
      <Select
        v-if="auth.isRoot"
        :model-value="classId"
        :options="classOptions"
        option-label="name"
        option-value="id"
        placeholder="전체 반"
        aria-label="보는 범위"
        @update:model-value="requests.selectClass"
      />
    </div>

    <p v-if="!error" class="count" role="status">
      {{ isLoading ? '불러오는 중이에요.' : `승인 대기 ${count}명` }}
    </p>

    <div v-if="error" class="message" role="alert">
      <p>{{ error.message }}</p>
      <Button label="다시 시도" @click="requests.load" />
    </div>

    <div v-else-if="!items.length && !isLoading" class="message">
      <p>승인을 기다리는 신청이 없어요.</p>
    </div>

    <!-- 좁은 화면에서 키보드로도 옆으로 넘길 수 있게 tabindex를 둔다. -->
    <div v-else-if="items.length" class="table-wrap" tabindex="0" :aria-busy="isLoading">
      <table>
        <caption>
          가입 승인 대기 목록
        </caption>
        <thead>
          <tr>
            <th scope="col">이름</th>
            <th scope="col">이메일</th>
            <th scope="col">반</th>
            <th scope="col">시연 동의</th>
            <th scope="col">신청</th>
            <th scope="col">처리</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="item in items" :key="item.id">
            <td class="name">{{ item.name }}</td>
            <td class="sub email">{{ item.email }}</td>
            <td>{{ item.class?.name ?? '반 없음' }}</td>
            <td>
              <span class="consent" :class="{ 'is-agreed': item.isDemoConsented }">
                {{ item.isDemoConsented ? '동의' : '미동의' }}
              </span>
            </td>
            <td class="sub">
              <time :datetime="item.createdAt" :title="formatDateTime(item.createdAt)">
                {{ formatRelative(item.createdAt) }}
              </time>
            </td>
            <td>
              <span class="actions">
                <Button
                  label="승인"
                  size="small"
                  :aria-label="`${item.name} 님 승인`"
                  @click="openDialog(item, false)"
                />
                <Button
                  label="거절"
                  size="small"
                  severity="danger"
                  variant="outlined"
                  :aria-label="`${item.name} 님 거절`"
                  @click="openDialog(item, true)"
                />
              </span>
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
      @page="requests.goToPage($event.page + 1)"
    />

    <SignupDecisionDialog
      v-if="target"
      :target="target"
      :is-reject="isReject"
      :is-submitting="isSubmitting"
      :error="dialogError"
      @confirm="handleConfirm"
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
  min-width: 820px;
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

.name {
  font-weight: 700;
}

.email {
  max-width: 280px;
  white-space: normal;
  overflow-wrap: anywhere;
}

.consent {
  padding: 3px 10px;
  border-radius: var(--radius-pill);
  background: var(--p-surface-100);
  color: var(--color-text-sub);
  font-size: 12px;
}

.consent.is-agreed {
  background: var(--color-surface-green);
  color: var(--color-primary-strong);
}

.actions {
  display: flex;
  gap: 6px;
}
</style>
