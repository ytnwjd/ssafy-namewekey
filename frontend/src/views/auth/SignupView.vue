<!-- 회원가입 신청. 신청하면 바로 로그인해 승인 대기 화면으로 간다. -->
<script setup>
import { CircleAlert, CircleCheck } from '@lucide/vue'
import Button from 'primevue/button'
import Checkbox from 'primevue/checkbox'
import InputText from 'primevue/inputtext'
import Select from 'primevue/select'
import { useToast } from 'primevue/usetoast'
import { computed, nextTick, onMounted, reactive, ref } from 'vue'
import { RouterLink, useRouter } from 'vue-router'

import { checkEmail, signup } from '@/api/auth'
import { fetchClasses } from '@/api/classes'
import { fetchJobRoles } from '@/api/profiles'
import SkillPicker from '@/components/signup/SkillPicker.vue'
import { useAuthStore } from '@/stores/auth'
import { emailError } from '@/utils/loginError'
import {
  MAX_DESIRED_ROLES,
  normalizeEmail,
  toggleRole,
  toSignupFailure,
  toSignupRequest,
  validateSignup,
} from '@/utils/signupForm'

// 오류가 난 첫 칸으로 이동할 때의 순서와 대상
const FIELD_IDS = {
  name: 'signup-name',
  email: 'signup-email',
  password: 'signup-password',
  passwordConfirm: 'signup-password-confirm',
  classId: 'signup-class',
  desiredRoles: 'signup-role-0',
  skills: 'signup-skill',
  termsAgreed: 'signup-terms',
}

const auth = useAuthStore()
const router = useRouter()
const toast = useToast()

const form = reactive({
  name: '',
  email: '',
  password: '',
  passwordConfirm: '',
  classId: null,
  desiredRoles: [],
  skills: [],
  termsAgreed: false,
  isDemoConsented: false,
})

const classes = ref([])
const jobRoles = ref([])
const isLoading = ref(true)
const loadError = ref('')

const fieldErrors = ref({})
const failure = ref('')
const isSubmitting = ref(false)

// 중복 확인을 마친 이메일. 입력이 바뀌면 다시 확인해야 한다.
const checkedEmail = ref('')
const isCheckingEmail = ref(false)
const isEmailChecked = computed(
  () => checkedEmail.value !== '' && checkedEmail.value === normalizeEmail(form.email),
)

function errorId(field) {
  return fieldErrors.value[field] ? `${FIELD_IDS[field]}-error` : undefined
}

function rank(slug) {
  return form.desiredRoles.indexOf(slug) + 1
}

async function loadOptions() {
  isLoading.value = true
  loadError.value = ''

  try {
    const [classList, roleList] = await Promise.all([fetchClasses(), fetchJobRoles()])

    classes.value = classList
    jobRoles.value = roleList
  } catch (error) {
    console.error(error)
    loadError.value = '반 · 직군 목록을 불러오지 못했어요.'
  } finally {
    isLoading.value = false
  }
}

function clearError(field) {
  if (fieldErrors.value[field]) {
    fieldErrors.value = { ...fieldErrors.value, [field]: '' }
  }
}

function pickRole(slug) {
  form.desiredRoles = toggleRole(form.desiredRoles, slug)
  clearError('desiredRoles')
}

async function handleEmailCheck() {
  if (isCheckingEmail.value) {
    return
  }

  const message = emailError(form.email)

  if (message) {
    fieldErrors.value = { ...fieldErrors.value, email: message }

    return
  }

  const email = normalizeEmail(form.email)

  isCheckingEmail.value = true
  clearError('email')

  try {
    const { isAvailable } = await checkEmail(email)

    // 기다리는 동안 이메일을 고쳤으면 결과를 버린다.
    if (email !== normalizeEmail(form.email)) {
      return
    }

    if (isAvailable) {
      checkedEmail.value = email
    } else {
      fieldErrors.value = { ...fieldErrors.value, email: '이미 사용 중인 이메일이에요.' }
    }
  } catch (error) {
    fieldErrors.value = { ...fieldErrors.value, email: error.message }
  } finally {
    isCheckingEmail.value = false
  }
}

async function focusFirstError() {
  const field = Object.keys(FIELD_IDS).find((key) => fieldErrors.value[key])

  if (field) {
    await nextTick()
    document.getElementById(FIELD_IDS[field])?.focus()
  }
}

async function loginAfterSignup() {
  try {
    await auth.login({ email: normalizeEmail(form.email), password: form.password })
  } catch (error) {
    console.error(error)
    toast.add({
      severity: 'info',
      summary: '회원가입 신청이 완료되었어요.',
      detail: '로그인하면 승인 상태를 확인할 수 있어요.',
      life: 5000,
    })
    await router.replace({ name: 'login' })

    return
  }

  // 토스트는 App.vue에 있어서 화면을 옮겨도 남는다.
  toast.add({
    severity: 'success',
    summary: '회원가입 신청이 완료되었어요.',
    detail: '관리자가 승인하면 서비스를 이용할 수 있어요.',
    life: 5000,
  })
  await router.replace({ name: 'pending' })
}

async function handleSubmit() {
  if (isSubmitting.value) {
    return
  }

  failure.value = ''
  fieldErrors.value = validateSignup(form, { checkedEmail: checkedEmail.value })

  if (Object.keys(fieldErrors.value).length) {
    await focusFirstError()

    return
  }

  isSubmitting.value = true

  try {
    await signup(toSignupRequest(form))
  } catch (error) {
    const { fields, message } = toSignupFailure(error)

    if (fields.email) {
      checkedEmail.value = ''
    }

    fieldErrors.value = fields
    failure.value = message
    isSubmitting.value = false
    await focusFirstError()

    return
  }

  // 로그인까지 마칠 때까지 다시 누르지 못하게 둔다.
  await loginAfterSignup()
  isSubmitting.value = false
}

onMounted(loadOptions)
</script>

<template>
  <div class="signup">
    <form class="card" novalidate @submit.prevent="handleSubmit">
      <h1>회원가입</h1>
      <p class="guide">
        가입 신청 후 우리 반 반장(반장이 없으면 운영자)이 승인하면 이용할 수 있어요.
      </p>

      <div v-if="loadError" class="load-error">
        <span role="alert">{{ loadError }}</span>
        <Button label="다시 시도" severity="secondary" size="small" @click="loadOptions" />
      </div>

      <template v-else>
        <section>
          <h2>계정</h2>

          <div class="field">
            <label for="signup-name">이름</label>
            <InputText
              id="signup-name"
              v-model="form.name"
              autocomplete="name"
              placeholder="실명을 입력하세요"
              maxlength="30"
              fluid
              :invalid="Boolean(fieldErrors.name)"
              :aria-describedby="errorId('name')"
              @input="clearError('name')"
            />
            <span v-if="fieldErrors.name" id="signup-name-error" class="field-error">
              {{ fieldErrors.name }}
            </span>
          </div>

          <div class="field">
            <label for="signup-email">이메일</label>
            <div class="row">
              <InputText
                id="signup-email"
                v-model="form.email"
                type="email"
                autocomplete="email"
                placeholder="ssafy@example.com"
                maxlength="254"
                fluid
                :invalid="Boolean(fieldErrors.email)"
                :aria-describedby="
                  errorId('email') ?? (isEmailChecked ? 'signup-email-ok' : undefined)
                "
                @input="clearError('email')"
              />
              <Button
                label="중복 확인"
                severity="secondary"
                outlined
                :loading="isCheckingEmail"
                @click="handleEmailCheck"
              />
            </div>
            <span v-if="fieldErrors.email" id="signup-email-error" class="field-error">
              {{ fieldErrors.email }}
            </span>
            <span v-else-if="isEmailChecked" id="signup-email-ok" class="field-ok" role="status">
              <CircleCheck :size="14" aria-hidden="true" />
              사용할 수 있는 이메일이에요.
            </span>
          </div>

          <div class="field">
            <label for="signup-password">비밀번호</label>
            <InputText
              id="signup-password"
              v-model="form.password"
              type="password"
              autocomplete="new-password"
              placeholder="8자 이상, 영문 + 숫자"
              maxlength="128"
              fluid
              :invalid="Boolean(fieldErrors.password)"
              :aria-describedby="errorId('password')"
              @input="clearError('password')"
            />
            <span v-if="fieldErrors.password" id="signup-password-error" class="field-error">
              {{ fieldErrors.password }}
            </span>
          </div>

          <div class="field">
            <label for="signup-password-confirm">비밀번호 확인</label>
            <InputText
              id="signup-password-confirm"
              v-model="form.passwordConfirm"
              type="password"
              autocomplete="new-password"
              placeholder="한 번 더 입력하세요"
              maxlength="128"
              fluid
              :invalid="Boolean(fieldErrors.passwordConfirm)"
              :aria-describedby="errorId('passwordConfirm')"
              @input="clearError('passwordConfirm')"
            />
            <span
              v-if="fieldErrors.passwordConfirm"
              id="signup-password-confirm-error"
              class="field-error"
            >
              {{ fieldErrors.passwordConfirm }}
            </span>
          </div>
        </section>

        <section>
          <h2>소속 · 희망 직군</h2>

          <div class="field">
            <label id="signup-class-label" for="signup-class">반</label>
            <Select
              v-model="form.classId"
              label-id="signup-class"
              :options="classes"
              option-label="name"
              option-value="id"
              placeholder="반을 선택하세요"
              :loading="isLoading"
              fluid
              :invalid="Boolean(fieldErrors.classId)"
              aria-labelledby="signup-class-label"
              @change="clearError('classId')"
            />
            <span v-if="fieldErrors.classId" id="signup-class-error" class="field-error">
              {{ fieldErrors.classId }}
            </span>
            <span class="hint">목록에 우리 반이 없으면 운영자에게 알려 주세요.</span>
          </div>

          <fieldset
            class="field"
            :aria-describedby="fieldErrors.desiredRoles ? 'signup-roles-error' : 'signup-role-hint'"
          >
            <legend>희망 직군 (1~{{ MAX_DESIRED_ROLES }}개)</legend>
            <div class="roles">
              <button
                v-for="(role, index) in jobRoles"
                :id="`signup-role-${index}`"
                :key="role.slug"
                type="button"
                class="role"
                :aria-pressed="rank(role.slug) > 0"
                @click="pickRole(role.slug)"
              >
                <span v-if="rank(role.slug)" class="rank">{{ rank(role.slug) }}순위</span>
                {{ role.name }}
              </button>
            </div>
            <span v-if="fieldErrors.desiredRoles" id="signup-roles-error" class="field-error">
              {{ fieldErrors.desiredRoles }}
            </span>
            <span id="signup-role-hint" class="hint">
              누른 순서가 희망 순위예요. 다시 누르면 빠지고, {{ MAX_DESIRED_ROLES }}개까지 고를 수
              있어요.
            </span>
          </fieldset>
        </section>

        <section>
          <h2>보유 기술 <span class="optional">(선택)</span></h2>
          <SkillPicker v-model="form.skills" :error="fieldErrors.skills" />
        </section>

        <section class="consents">
          <h2>동의</h2>

          <div class="consent">
            <Checkbox
              v-model="form.termsAgreed"
              binary
              input-id="signup-terms"
              :invalid="Boolean(fieldErrors.termsAgreed)"
              :aria-describedby="errorId('termsAgreed') ?? 'signup-terms-hint'"
              @change="clearError('termsAgreed')"
            />
            <label for="signup-terms">
              <span>이용약관 · 개인정보 수집 동의 <span class="required">(필수)</span></span>
              <span id="signup-terms-hint" class="hint">
                프로필과 작성한 글이 자료 공유 AI 초안 등 일부 기능에서 LLM으로 처리돼요.
              </span>
            </label>
          </div>
          <span v-if="fieldErrors.termsAgreed" id="signup-terms-error" class="field-error">
            {{ fieldErrors.termsAgreed }}
          </span>

          <div class="consent">
            <Checkbox
              v-model="form.isDemoConsented"
              binary
              input-id="signup-demo"
              aria-describedby="signup-demo-hint"
            />
            <label for="signup-demo">
              <span>시연 · 발표 데이터 활용 동의 <span class="optional">(선택)</span></span>
              <span id="signup-demo-hint" class="hint">
                동의하지 않으면 시연 화면에서 이름과 프로필이 가려져요.
              </span>
            </label>
          </div>
        </section>

        <div v-if="failure" class="failure">
          <CircleAlert :size="16" aria-hidden="true" />
          <span role="alert">{{ failure }}</span>
        </div>

        <Button
          type="submit"
          label="가입 신청"
          fluid
          :loading="isSubmitting"
          :disabled="isLoading"
        />
      </template>

      <p class="login">
        이미 계정이 있나요?
        <RouterLink :to="{ name: 'login' }">로그인</RouterLink>
      </p>
    </form>
  </div>
</template>

<style scoped>
.signup {
  display: flex;
  justify-content: center;
  min-height: 100vh;
  padding: 56px 24px;
  background: var(--color-bg);
}

.card {
  display: flex;
  flex-direction: column;
  gap: 18px;
  width: 100%;
  max-width: 560px;
  height: fit-content;
  padding: 40px;
  border: 1px solid var(--color-border);
  border-radius: var(--radius-card);
  background: var(--color-card);
  font-size: 14px;
  line-height: 20px;
}

.card p {
  margin: 0;
}

h1 {
  margin: 0;
  font-size: 24px;
  line-height: 32px;
  font-weight: 700;
}

h2 {
  margin: 0;
  font-size: 16px;
  line-height: 24px;
  font-weight: 700;
}

section {
  display: flex;
  flex-direction: column;
  gap: 14px;
  padding-top: 18px;
  border-top: 1px solid var(--color-border);
}

fieldset {
  margin: 0;
  padding: 0;
  border: 0;
}

legend {
  margin-bottom: 6px;
  padding: 0;
}

.field {
  display: flex;
  flex-direction: column;
  gap: 6px;
  font-weight: 500;
}

.row {
  display: flex;
  gap: 8px;
}

.row .p-button {
  flex: none;
}

.roles {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}

.role {
  display: flex;
  align-items: center;
  gap: 6px;
  padding: 8px 14px;
  border: 1px solid var(--color-border);
  border-radius: var(--radius-pill);
  background: var(--color-card);
  color: var(--color-text);
  font: inherit;
  cursor: pointer;
}

.role[aria-pressed='true'] {
  border-color: var(--color-primary-strong);
  background: var(--color-surface-green);
}

.rank {
  color: var(--color-primary-strong);
  font-size: 12px;
  font-weight: 700;
}

.consent {
  display: flex;
  align-items: flex-start;
  gap: 10px;
  font-weight: 500;
}

.consent label {
  display: flex;
  flex-direction: column;
  gap: 2px;
}

.hint,
.optional {
  color: var(--color-text-sub);
  font-size: 12px;
  line-height: 16px;
  font-weight: 400;
}

.required {
  color: var(--color-danger);
  font-size: 12px;
}

.field-error,
.field-ok {
  font-size: 12px;
  line-height: 16px;
  font-weight: 400;
}

.field-error {
  color: var(--color-danger);
}

.field-ok {
  display: flex;
  align-items: center;
  gap: 4px;
  color: var(--color-primary-strong);
}

.load-error,
.failure {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 10px 12px;
  border-radius: var(--radius-control);
  background: var(--color-surface-peach);
  color: var(--color-danger);
  font-size: 12px;
  line-height: 16px;
  font-weight: 500;
}

.load-error {
  justify-content: space-between;
}

.failure svg {
  flex: none;
}

.guide,
.login {
  color: var(--color-text-sub);
}

.login {
  text-align: center;
}

.login a {
  color: var(--color-primary-strong);
  font-weight: 500;
}

@media (max-width: 600px) {
  .signup {
    padding: 0;
  }

  .card {
    min-height: 100vh;
    padding: 32px 16px;
    border: 0;
    border-radius: 0;
  }
}
</style>
