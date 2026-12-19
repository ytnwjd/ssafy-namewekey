<script setup>
import Button from 'primevue/button'
import { computed } from 'vue'
import { useRouter } from 'vue-router'

import { useFeedbackDialog } from '@/composables/useFeedbackDialog'
import { useAuthStore } from '@/stores/auth'
import { clearPageError, ERROR_KIND } from '@/utils/pageError'

const CONTENT = {
  [ERROR_KIND.NOT_FOUND]: {
    code: '404',
    title: '페이지를 찾을 수 없어요',
    description: '주소가 바뀌었거나 삭제된 페이지예요.',
    action: '홈으로',
  },
  [ERROR_KIND.SERVER]: {
    code: '500',
    title: '잠시 문제가 생겼어요',
    description: '곧 고칠게요. 잠시 후 다시 시도해 주세요.',
    action: '다시 시도',
  },
  [ERROR_KIND.NETWORK]: {
    code: '연결',
    title: '인터넷 연결을 확인해 주세요',
    description: '연결을 확인한 뒤 새로 고침해 주세요.',
    action: '새로 고침',
  },
}

const props = defineProps({
  kind: { type: String, default: ERROR_KIND.NOT_FOUND },
  retryPath: { type: String, default: null },
})

const router = useRouter()
const auth = useAuthStore()
const feedback = useFeedbackDialog()

const content = computed(() => CONTENT[props.kind])

function openFeedback() {
  feedback.open({ category: 'bug', context: `${content.value.code} 에러 화면` })
}

function handleAction() {
  if (props.kind === ERROR_KIND.NOT_FOUND) {
    clearPageError()
    router.push('/')

    return
  }

  if (props.retryPath) {
    window.location.assign(props.retryPath)
  } else {
    window.location.reload()
  }
}
</script>

<template>
  <section class="error-card" role="alert">
    <span class="code num" :class="`is-${kind}`">{{ content.code }}</span>
    <h1>{{ content.title }}</h1>
    <p>{{ content.description }}</p>
    <div class="actions">
      <Button :label="content.action" @click="handleAction" />
      <!-- 승인 전에는 피드백을 보낼 수 없어 숨긴다 -->
      <Button
        v-if="auth.isApproved"
        label="피드백 보내기"
        severity="secondary"
        variant="outlined"
        @click="openFeedback"
      />
    </div>
  </section>
</template>

<style scoped>
.error-card {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 16px;
  max-width: 480px;
  margin: 48px auto;
  padding: 40px 32px;
  border: 1px solid var(--color-border);
  border-radius: var(--radius-card);
  background: var(--color-card);
  text-align: center;
}

.code {
  padding: 8px 20px;
  border-radius: var(--radius-card);
  font-size: 40px;
  line-height: 48px;
  font-weight: 700;
}

.code.is-notFound {
  background: var(--color-surface-green);
  color: var(--color-primary-strong);
}

.code.is-server {
  background: var(--color-surface-peach);
  color: var(--color-accent-strong);
}

.code.is-network {
  background: var(--p-surface-100);
  color: var(--color-text-sub);
}

h1 {
  margin: 0;
  font-size: 20px;
  line-height: 28px;
  font-weight: 700;
}

.actions {
  display: flex;
  flex-wrap: wrap;
  justify-content: center;
  gap: 8px;
}

p {
  margin: 0;
  color: var(--color-text-sub);
  font-size: 14px;
  line-height: 20px;
}
</style>
