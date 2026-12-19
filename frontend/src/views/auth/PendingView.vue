<!-- 승인 대기 · 거절 안내. 승인되면 홈으로 간다. -->
<script setup>
import { CircleX, Clock } from '@lucide/vue'
import Button from 'primevue/button'
import { computed, onMounted, onUnmounted, ref } from 'vue'
import { useRouter } from 'vue-router'

import { useLogout } from '@/composables/useLogout'
import { useAuthStore } from '@/stores/auth'

const auth = useAuthStore()
const router = useRouter()
const { isLoggingOut, logout } = useLogout()

const rejectedReason = ref('')
const errorMessage = ref('')
const isChecking = ref(false)

const isRejected = computed(() => auth.user?.status === 'rejected')
const className = computed(() => auth.user?.class?.name)

async function checkStatus() {
  if (isChecking.value) {
    return
  }

  isChecking.value = true
  errorMessage.value = ''

  try {
    rejectedReason.value = await auth.refreshStatus()
  } catch (error) {
    errorMessage.value = error.message

    return
  } finally {
    isChecking.value = false
  }

  if (auth.isApproved) {
    await router.replace({ name: 'main' })
  }
}

// 기다리는 동안 다른 일을 하다가 돌아오면 다시 확인한다.
function handleVisibilityChange() {
  if (document.visibilityState === 'visible') {
    checkStatus()
  }
}

onMounted(() => {
  checkStatus()
  document.addEventListener('visibilitychange', handleVisibilityChange)
})

onUnmounted(() => document.removeEventListener('visibilitychange', handleVisibilityChange))
</script>

<template>
  <section class="card">
    <template v-if="isRejected">
      <span class="icon is-rejected"><CircleX :size="30" aria-hidden="true" /></span>
      <h1>가입이 승인되지 않았어요</h1>
      <p>아래 사유를 확인해 주세요.</p>
      <div class="reason">
        <span>거절 사유</span>
        <b>{{ rejectedReason || '등록된 사유가 없어요.' }}</b>
      </div>
    </template>

    <template v-else>
      <span class="icon is-pending"><Clock :size="30" aria-hidden="true" /></span>
      <h1>가입 승인을 기다리고 있어요</h1>
      <p>
        {{ className ? `${className} 반장이` : '관리자가' }} 확인하면 바로 이용할 수 있어요.<br />
        보통 하루 안에 처리돼요.
      </p>
      <dl class="info">
        <dt>이름</dt>
        <dd>{{ auth.user?.name }}</dd>
        <template v-if="className">
          <dt>반</dt>
          <dd>{{ className }}</dd>
        </template>
      </dl>
    </template>

    <p v-if="errorMessage" class="error" role="alert">{{ errorMessage }}</p>

    <Button label="승인 상태 확인" fluid :loading="isChecking" @click="checkStatus" />
    <Button
      label="로그아웃"
      severity="secondary"
      variant="outlined"
      fluid
      :loading="isLoggingOut"
      @click="logout"
    />
  </section>
</template>

<style scoped>
.card {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 16px;
  max-width: 460px;
  margin: 72px auto;
  padding: 40px;
  border: 1px solid var(--color-border);
  border-radius: var(--radius-card);
  background: var(--color-card);
  font-size: 14px;
  line-height: 22px;
  text-align: center;
}

.icon {
  display: flex;
  padding: 17px;
  border-radius: var(--radius-pill);
}

.icon.is-pending {
  background: var(--color-surface-green);
  color: var(--color-primary-strong);
}

.icon.is-rejected {
  background: var(--color-surface-peach);
  color: var(--color-accent-strong);
}

h1 {
  margin: 0;
  font-size: 20px;
  line-height: 28px;
  font-weight: 700;
}

p {
  margin: 0;
  color: var(--color-text-sub);
}

.error {
  color: var(--color-danger);
}

.info,
.reason {
  width: 100%;
  margin: 0;
  padding: 14px 16px;
  border-radius: var(--radius-control);
  text-align: left;
  overflow-wrap: anywhere;
}

.info {
  display: grid;
  grid-template-columns: 80px 1fr;
  gap: 8px 12px;
  background: var(--color-bg);
}

.info dt,
.reason span {
  color: var(--color-text-sub);
}

.info dd {
  margin: 0;
  font-weight: 500;
}

.reason {
  display: flex;
  flex-direction: column;
  background: var(--color-surface-peach);
}

.reason b {
  color: var(--color-accent-strong);
  white-space: pre-line;
}

@media (max-width: 900px) {
  .card {
    margin: 24px auto;
    padding: 32px 16px;
  }
}
</style>
