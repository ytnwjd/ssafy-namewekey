<!-- 반장 지정 · 해제. 루트만. 반을 고르면 승인된 구성원이 나오고 반마다 반장은 2명까지. -->
<script setup>
import Button from 'primevue/button'
import Dialog from 'primevue/dialog'
import Select from 'primevue/select'
import { useToast } from 'primevue/usetoast'
import { computed, onMounted, ref } from 'vue'

import { fetchClassMembers, updateClassMemberRole } from '@/api/admin'
import { fetchClasses } from '@/api/classes'
import AdminTabs from '@/components/admin/AdminTabs.vue'
import BaseBadge from '@/components/common/BaseBadge.vue'
import { CLASS_LEADER_LIMIT, canAssignLeader, leaderSummary } from '@/utils/classLeaders'
import { formatDateTime, formatRelative } from '@/utils/date'

const toast = useToast()

const classes = ref([])
const classId = ref(null)
const members = ref([])
const isLoading = ref(false)
const error = ref(null)

const target = ref(null)
const savingId = ref(null)

const summary = computed(() => leaderSummary(members.value))
const isFull = computed(
  () => !members.value.some((member) => canAssignLeader(member, members.value)),
)

let lastRequest = 0

async function loadMembers() {
  if (classId.value === null) {
    return
  }

  const request = ++lastRequest

  isLoading.value = true
  error.value = null

  try {
    const data = await fetchClassMembers(classId.value)

    // 반을 빨리 바꿔도 늦게 온 이전 반의 결과로 덮어쓰지 않는다.
    if (request === lastRequest) {
      members.value = data
    }
  } catch (failure) {
    if (request === lastRequest) {
      members.value = []
      error.value = failure
    }
  } finally {
    if (request === lastRequest) {
      isLoading.value = false
    }
  }
}

async function loadClasses() {
  try {
    classes.value = await fetchClasses()
    classId.value = classes.value[0]?.id ?? null
    await loadMembers()
  } catch (failure) {
    error.value = failure
  }
}

function selectClass(value) {
  classId.value = value
  members.value = []

  return loadMembers()
}

async function changeRole(member, role) {
  if (savingId.value !== null) {
    return
  }

  savingId.value = member.id

  try {
    await updateClassMemberRole(classId.value, member.id, role)
    toast.add({
      severity: 'success',
      summary: `${member.name} 님을 반장${role === 'leader' ? '으로 지정했어요' : '에서 해제했어요'}.`,
      life: 3000,
    })
  } catch (failure) {
    // 다른 루트가 먼저 바꿨을 수 있으니 목록을 새로 고친다.
    toast.add({ severity: 'warn', summary: failure.message, life: 5000 })
  } finally {
    savingId.value = null
    target.value = null
  }

  await loadMembers()
}

function handleDialogVisible(visible) {
  if (!visible && savingId.value === null) {
    target.value = null
  }
}

onMounted(() => {
  loadClasses()
})
</script>

<template>
  <section class="page">
    <AdminTabs />

    <div class="heading">
      <div>
        <h1>반장 지정</h1>
        <p>
          반마다 반장은 {{ CLASS_LEADER_LIMIT }}명까지예요. 반장은 자기 반 관리자 화면(가입 승인
          등)을 써요.
        </p>
      </div>
      <Select
        :model-value="classId"
        :options="classes"
        option-label="name"
        option-value="id"
        placeholder="반 선택"
        aria-label="반 선택"
        @update:model-value="selectClass"
      />
    </div>

    <p v-if="!error" class="count" role="status">
      {{ isLoading ? '불러오는 중이에요.' : `구성원 ${members.length}명 · ${summary}` }}
    </p>

    <div v-if="error" class="message" role="alert">
      <p>{{ error.message }}</p>
      <Button label="다시 시도" @click="classes.length ? loadMembers() : loadClasses()" />
    </div>

    <div v-else-if="!members.length && !isLoading" class="message">
      <p>승인된 구성원이 없어요.</p>
    </div>

    <div v-else-if="members.length" class="table-wrap" tabindex="0" :aria-busy="isLoading">
      <table>
        <caption>
          반 구성원 목록
        </caption>
        <thead>
          <tr>
            <th scope="col">이름</th>
            <th scope="col">이메일</th>
            <th scope="col">역할</th>
            <th scope="col">가입</th>
            <th scope="col">처리</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="member in members" :key="member.id">
            <td class="name">{{ member.name }}</td>
            <td class="sub email">{{ member.email }}</td>
            <td>
              <BaseBadge v-if="member.role === 'leader'" variant="green">반장</BaseBadge>
              <span v-else class="sub">구성원</span>
            </td>
            <td class="sub">
              <time :datetime="member.createdAt" :title="formatDateTime(member.createdAt)">
                {{ formatRelative(member.createdAt) }}
              </time>
            </td>
            <td>
              <Button
                v-if="member.role === 'leader'"
                label="해제"
                size="small"
                severity="danger"
                variant="outlined"
                :aria-label="`${member.name} 님 반장 해제`"
                :disabled="savingId !== null"
                @click="target = member"
              />
              <Button
                v-else
                label="반장 지정"
                size="small"
                :aria-label="`${member.name} 님 반장 지정`"
                :disabled="!canAssignLeader(member, members) || savingId !== null"
                :loading="savingId === member.id"
                @click="changeRole(member, 'leader')"
              />
            </td>
          </tr>
        </tbody>
      </table>
    </div>

    <p v-if="isFull && members.length" class="sub">
      반장이 {{ CLASS_LEADER_LIMIT }}명이에요. 새로 지정하려면 먼저 한 명을 해제하세요.
    </p>

    <Dialog
      :visible="Boolean(target)"
      modal
      header="반장을 해제할까요?"
      :draggable="false"
      :closable="savingId === null"
      :style="{ width: '420px', maxWidth: 'calc(100vw - 32px)' }"
      @update:visible="handleDialogVisible"
    >
      <p v-if="target" class="dialog-text">
        {{ target.name }} 님은 바로 일반 구성원이 되고 관리자 화면에 들어올 수 없어요.
      </p>
      <template #footer>
        <Button
          label="취소"
          severity="secondary"
          variant="outlined"
          :disabled="savingId !== null"
          @click="target = null"
        />
        <Button
          label="해제"
          severity="danger"
          :loading="savingId !== null"
          @click="changeRole(target, 'member')"
        />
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

.name {
  font-weight: 700;
}

.email {
  max-width: 280px;
  white-space: normal;
  overflow-wrap: anywhere;
}

.dialog-text {
  margin: 0;
}
</style>
