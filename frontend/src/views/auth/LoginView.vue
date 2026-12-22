<script setup>
import { CircleAlert } from '@lucide/vue'
import Button from 'primevue/button'
import InputText from 'primevue/inputtext'
import { computed, nextTick, onUnmounted, reactive, ref } from 'vue'
import { RouterLink, useRoute, useRouter } from 'vue-router'

import logoUrl from '@/assets/images/logo-header.png'
import { useAuthStore } from '@/stores/auth'
import { formatRemaining } from '@/utils/duration'
import { toLoginFailure, validateLogin } from '@/utils/loginError'
import { toSafePath } from '@/utils/redirect'

// 로그인 화면 오른쪽 기능 목록. 서비스가 무엇을 담고 있는지 목차처럼 보여 준다.
const CONTENTS = [
  { title: '반 친구 위키', body: '이력 · 회고 · 면접 후기를 서로 고쳐 쓰며 키워요.' },
  { title: '실시간 채팅', body: '반 채팅방에서 공고와 코테 문제를 바로 나눠요.' },
  { title: '맞춤 채용 공고', body: '내 기술 스택에 맞는 공고와 마감일을 모아 봐요.' },
  { title: '개발자 트렌드', body: '요즘 많이 쓰이는 기술과 기업 소식을 따라가요.' },
]

const auth = useAuthStore()
const route = useRoute()
const router = useRouter()

const form = reactive({ email: '', password: '' })
const fieldErrors = ref({})
const failure = ref('')
const isSubmitting = ref(false)
// 제한은 이메일마다 걸리므로 다른 이메일로는 바로 로그인할 수 있다.
const lock = reactive({ email: '', until: 0 })
const now = ref(Date.now())

const emailKey = computed(() => form.email.trim().toLowerCase())
const remaining = computed(() => Math.ceil((lock.until - now.value) / 1000))
const isLocked = computed(() => remaining.value > 0 && lock.email === emailKey.value)

let timer = null

function stopTimer() {
  clearInterval(timer)
  timer = null
}

function startLock(email, seconds) {
  stopTimer()

  lock.email = email
  now.value = Date.now()
  lock.until = now.value + seconds * 1000

  timer = setInterval(() => {
    now.value = Date.now()

    if (remaining.value <= 0) {
      stopTimer()
      failure.value = ''
    }
  }, 1000)
}

function focusField(id) {
  return nextTick(() => document.getElementById(id)?.focus())
}

async function handleSubmit() {
  if (isSubmitting.value || isLocked.value) {
    return
  }

  failure.value = ''
  fieldErrors.value = validateLogin(form)

  const [firstError] = Object.keys(fieldErrors.value)

  if (firstError) {
    await focusField(`login-${firstError}`)

    return
  }

  isSubmitting.value = true

  const email = emailKey.value

  try {
    await auth.login({ email, password: form.password })
  } catch (error) {
    const { message, retryAfter } = toLoginFailure(error)

    failure.value = message

    if (retryAfter > 0) {
      startLock(email, retryAfter)
    } else {
      await focusField('login-password')
    }

    return
  } finally {
    isSubmitting.value = false
  }

  await router.replace(toSafePath(route.query.redirect))
}

onUnmounted(stopTimer)
</script>

<template>
  <div class="login">
    <header class="top">
      <p class="brand">
        <!-- 바로 옆에 서비스 이름이 있어 대체 텍스트는 비운다. -->
        <img :src="logoUrl" alt="" width="68" height="32" />
        <span>남의 WeKey</span>
      </p>
      <RouterLink :to="{ name: 'signup' }" class="top-link">회원가입</RouterLink>
    </header>

    <div class="body">
      <form class="form" novalidate @submit.prevent="handleSubmit">
        <h1>남의 WeKey에<br />로그인</h1>
        <p class="guide">가입 승인을 받은 계정으로 로그인하세요.</p>

        <p v-if="auth.isExpired" class="notice" role="status">
          로그인이 만료됐어요. 다시 로그인해 주세요.
        </p>

        <div class="field">
          <label for="login-email">이메일</label>
          <InputText
            id="login-email"
            v-model="form.email"
            type="email"
            autocomplete="username"
            placeholder="ssafy@example.com"
            maxlength="254"
            fluid
            :invalid="Boolean(fieldErrors.email)"
            :aria-describedby="fieldErrors.email ? 'login-email-error' : undefined"
          />
          <span v-if="fieldErrors.email" id="login-email-error" class="field-error">
            {{ fieldErrors.email }}
          </span>
        </div>

        <div class="field">
          <label for="login-password">비밀번호</label>
          <InputText
            id="login-password"
            v-model="form.password"
            type="password"
            autocomplete="current-password"
            placeholder="비밀번호를 입력하세요"
            maxlength="128"
            fluid
            :invalid="Boolean(fieldErrors.password)"
            :aria-describedby="fieldErrors.password ? 'login-password-error' : undefined"
          />
          <span v-if="fieldErrors.password" id="login-password-error" class="field-error">
            {{ fieldErrors.password }}
          </span>
        </div>

        <div v-if="failure" class="failure">
          <CircleAlert :size="16" aria-hidden="true" />
          <div>
            <span role="alert">{{ failure }}</span>
            <!-- 매초 바뀌므로 화면 읽기 프로그램이 계속 읽지 않게 alert 밖에 둔다. -->
            <span v-if="isLocked" class="num" role="timer">
              {{ formatRemaining(remaining) }} 후 다시 시도할 수 있어요.
            </span>
          </div>
        </div>

        <Button type="submit" label="로그인" :loading="isSubmitting" :disabled="isLocked" />

        <p class="signup">
          아직 계정이 없나요?
          <RouterLink :to="{ name: 'signup' }">회원가입 신청</RouterLink>
        </p>
      </form>

      <section class="contents" aria-label="WeKey에서 할 수 있는 것">
        <ol>
          <li v-for="(item, index) in CONTENTS" :key="item.title">
            <span class="index num" aria-hidden="true">{{
              String(index + 1).padStart(2, '0')
            }}</span>
            <div>
              <p class="item-title">{{ item.title }}</p>
              <p class="item-body">{{ item.body }}</p>
            </div>
          </li>
        </ol>
      </section>
    </div>
  </div>
</template>

<style scoped>
.login {
  display: flex;
  flex-direction: column;
  min-height: 100vh;
  border-top: 4px solid var(--color-primary-strong);
}

.top {
  display: flex;
  align-items: center;
  justify-content: space-between;
  width: 100%;
  max-width: 1040px;
  margin: 0 auto;
  padding: 16px 24px;
}

.brand {
  display: flex;
  align-items: center;
  gap: 10px;
  margin: 0;
  font-size: 16px;
  line-height: 24px;
  font-weight: 700;
}

.top-link {
  color: var(--color-primary-strong);
  font-size: 14px;
  line-height: 20px;
  font-weight: 600;
}

.body {
  display: grid;
  grid-template-columns: minmax(0, 380px) minmax(0, 1fr);
  /* 두 열의 맨 아래(회원가입 안내 줄 · 마지막 구분선)를 맞춘다 */
  align-items: end;
  gap: 96px;
  width: 100%;
  max-width: 1040px;
  margin: 0 auto;
  padding: 72px 24px 48px;
}

.form {
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  gap: 16px;
  font-size: 14px;
  line-height: 20px;
}

.form p {
  margin: 0;
}

h1 {
  margin: 0;
  font-size: 28px;
  line-height: 36px;
  font-weight: 700;
}

.guide,
.signup {
  color: var(--color-text-sub);
}

.form .guide {
  margin-bottom: 8px;
}

.field {
  display: flex;
  flex-direction: column;
  gap: 6px;
  width: 100%;
  font-weight: 500;
}

.field-error {
  color: var(--color-danger);
  font-size: 12px;
  line-height: 16px;
}

.notice,
.failure {
  width: 100%;
  padding: 10px 12px;
  border-left: 3px solid;
  font-size: 12px;
  line-height: 16px;
  font-weight: 500;
}

.notice {
  border-color: var(--color-primary);
  background: var(--color-surface-green);
}

.failure {
  display: flex;
  gap: 8px;
  border-color: var(--color-danger);
  background: var(--color-surface-peach);
  color: var(--color-danger);
}

.failure svg {
  flex: none;
}

.failure div {
  display: flex;
  flex-direction: column;
}

.form :deep(.p-button) {
  min-width: 120px;
  margin-top: 4px;
}

.signup a {
  color: var(--color-primary-strong);
  font-weight: 500;
}

ol {
  margin: 0;
  padding: 0;
  border-top: 1px solid var(--color-text);
  list-style: none;
}

li {
  display: flex;
  gap: 20px;
  padding: 16px 0;
  border-bottom: 1px solid var(--color-border);
}

li p {
  margin: 0;
}

.index {
  flex: none;
  width: 24px;
  color: var(--color-primary-strong);
  font-size: 13px;
  font-weight: 600;
  line-height: 24px;
}

.item-title {
  font-size: 16px;
  line-height: 24px;
  font-weight: 600;
}

.item-body {
  color: var(--color-text-sub);
  font-size: 14px;
  line-height: 20px;
}

@media (max-width: 860px) {
  .body {
    grid-template-columns: minmax(0, 1fr);
    gap: 48px;
    padding: 32px 16px;
  }

  .top {
    padding: 12px 16px;
  }

  h1 {
    font-size: 24px;
    line-height: 32px;
  }

  .form :deep(.p-button) {
    width: 100%;
  }
}
</style>
