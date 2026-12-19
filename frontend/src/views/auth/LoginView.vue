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

const TAGS = ['#코테 복기', '#면접 후기', '#Spring', '#Kafka']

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
    <section class="intro">
      <p class="brand">
        <!-- 바로 옆에 서비스 이름이 있어 대체 텍스트는 비운다. -->
        <span class="brand-logo"><img :src="logoUrl" alt="" width="68" height="32" /></span>
        <span>남의 WeKey</span>
      </p>
      <p class="slogan">우리 반 친구들과<br />취준 정보를 함께 키워요</p>
      <p class="description">
        반 친구 위키 · 실시간 채팅 · 맞춤 채용 정보 · 개발자 트렌드를 한 곳에서
      </p>
      <ul class="tags">
        <li v-for="tag in TAGS" :key="tag">{{ tag }}</li>
      </ul>
    </section>

    <section class="panel">
      <form class="form" novalidate @submit.prevent="handleSubmit">
        <h1>로그인</h1>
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

        <Button type="submit" label="로그인" fluid :loading="isSubmitting" :disabled="isLocked" />

        <p class="signup">
          아직 계정이 없나요?
          <RouterLink :to="{ name: 'signup' }">회원가입</RouterLink>
        </p>
      </form>
    </section>
  </div>
</template>

<style scoped>
.login {
  display: flex;
  min-height: 100vh;
}

.intro,
.panel {
  flex: 1 1 0;
  display: flex;
  justify-content: center;
}

.intro {
  flex-direction: column;
  gap: 20px;
  padding: 80px 72px;
  background: var(--color-primary-strong);
  color: var(--color-card);
}

.intro p {
  margin: 0;
}

.brand {
  display: flex;
  align-items: center;
  gap: 12px;
  font-size: 20px;
  line-height: 28px;
  font-weight: 700;
}

.brand-logo {
  display: flex;
  padding: 6px 8px;
  border-radius: var(--radius-control);
  background: var(--color-card);
}

.slogan {
  font-size: 32px;
  line-height: 44px;
  font-weight: 700;
}

.description {
  color: var(--color-surface-green);
  font-size: 15px;
  line-height: 24px;
}

.tags {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  margin: 0;
  padding: 0;
  list-style: none;
}

.tags li {
  padding: 4px 12px;
  border-radius: var(--radius-pill);
  background: color-mix(in srgb, var(--color-card) 15%, transparent);
  font-size: 12px;
  line-height: 16px;
}

.panel {
  align-items: center;
  padding: 64px 40px;
}

.form {
  display: flex;
  flex-direction: column;
  gap: 18px;
  width: 100%;
  max-width: 400px;
  font-size: 14px;
  line-height: 20px;
}

.form p {
  margin: 0;
}

h1 {
  margin: 0;
  font-size: 24px;
  line-height: 32px;
  font-weight: 700;
}

.guide,
.signup {
  color: var(--color-text-sub);
}

.field {
  display: flex;
  flex-direction: column;
  gap: 6px;
  font-weight: 500;
}

.field-error {
  color: var(--color-danger);
  font-size: 12px;
  line-height: 16px;
}

.notice,
.failure {
  padding: 10px 12px;
  border-radius: var(--radius-control);
  font-size: 12px;
  line-height: 16px;
  font-weight: 500;
}

.notice {
  background: var(--color-surface-green);
}

.failure {
  display: flex;
  gap: 8px;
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

.signup {
  text-align: center;
}

.signup a {
  color: var(--color-primary-strong);
  font-weight: 500;
}

@media (max-width: 900px) {
  .login {
    flex-direction: column;
  }

  .intro {
    flex: none;
    gap: 12px;
    padding: 32px 16px;
  }

  .slogan {
    font-size: 24px;
    line-height: 32px;
  }

  .tags {
    display: none;
  }

  .panel {
    align-items: flex-start;
    padding: 32px 16px;
  }
}
</style>
