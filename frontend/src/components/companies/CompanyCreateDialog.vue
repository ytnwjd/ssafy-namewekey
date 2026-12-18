<!-- 기업 추가. 이름을 쓰는 동안 비슷한 기업을 먼저 보여 줘서 같은 기업이 두 번 생기지 않게 한다. -->
<script setup>
import Button from 'primevue/button'
import Dialog from 'primevue/dialog'
import InputText from 'primevue/inputtext'
import { useToast } from 'primevue/usetoast'
import { computed, onBeforeUnmount, reactive, ref, watch } from 'vue'
import { RouterLink } from 'vue-router'

import { createCompany, fetchCompanies } from '@/api/companies'
import {
  ALIAS_MAX,
  ALIASES_MAX,
  companySubmitError,
  createCompanyForm,
  INDUSTRY_MAX,
  NAME_MAX,
  SIMILAR_MAX,
  toCompanyPayload,
  validateCompanyForm,
} from '@/utils/companies'

const props = defineProps({
  /** 이름 칸에 미리 넣을 값. 목록에서 찾지 못한 검색어 */
  initialName: { type: String, default: '' },
})

const emit = defineEmits(['close', 'created'])

/** 이름을 다 쓸 때까지 기다렸다가 찾는다 (ms). */
const SEARCH_DELAY = 300

const FIELD_IDS = {
  name: 'company-name',
  aliases: 'company-aliases',
  industry: 'company-industry',
}

const toast = useToast()

const form = reactive({ ...createCompanyForm(), name: props.initialName })
const fieldErrors = ref({})
const submitError = ref('')
// 서버가 겹친다고 알려 준 기업 (보내기 전 안내보다 정확하다)
const duplicates = ref([])
const similar = ref([])
const isSubmitting = ref(false)

const shownCandidates = computed(() => (duplicates.value.length ? duplicates.value : similar.value))

let timer = null
let controller = null

async function findSimilar(name) {
  controller?.abort()
  controller = new AbortController()
  const { signal } = controller

  try {
    const data = await fetchCompanies({ q: name, pageSize: SIMILAR_MAX, signal })
    similar.value = data.results
  } catch {
    // 안내일 뿐이라 실패해도 추가는 막지 않는다
    if (!signal.aborted) {
      similar.value = []
    }
  }
}

// 이름이 바뀌면 잠깐 기다렸다가 비슷한 기업을 찾는다. 서버가 알려 준 겹침은 이름을 고치면 지운다
watch(
  () => form.name.trim(),
  (name) => {
    clearTimeout(timer)
    controller?.abort()
    // 이전 이름으로 찾은 결과는 새 이름과 맞지 않으므로 바로 지운다
    similar.value = []

    if (duplicates.value.length || submitError.value) {
      duplicates.value = []
      submitError.value = ''
    }

    if (!name) {
      return
    }

    timer = setTimeout(() => findSimilar(name), SEARCH_DELAY)
  },
  // 검색어를 미리 넣고 열었으면 바로 비슷한 기업을 찾는다
  { immediate: true },
)

function focusFirstError(errors) {
  const field = Object.keys(FIELD_IDS).find((key) => errors[key])

  if (field) {
    document.getElementById(FIELD_IDS[field])?.focus()
  }
}

async function handleSubmit() {
  if (isSubmitting.value) {
    return
  }

  const errors = validateCompanyForm(form)

  fieldErrors.value = errors
  submitError.value = ''

  if (Object.keys(errors).length) {
    focusFirstError(errors)
    return
  }

  isSubmitting.value = true

  let company

  try {
    company = await createCompany(toCompanyPayload(form))
  } catch (error) {
    const { fields, message, candidates } = companySubmitError(error)

    fieldErrors.value = fields
    submitError.value = message
    duplicates.value = candidates
    focusFirstError(fields)
    return
  } finally {
    isSubmitting.value = false
  }

  toast.add({
    severity: 'success',
    summary: `${company.name}을(를) 추가했어요.`,
    detail: '기업 위키에 아는 내용을 채워 주세요.',
    life: 4000,
  })
  emit('created', company)
}

function handleVisible(visible) {
  if (!visible && !isSubmitting.value) {
    emit('close')
  }
}

onBeforeUnmount(() => {
  clearTimeout(timer)
  controller?.abort()
})
</script>

<template>
  <Dialog
    :visible="true"
    modal
    header="기업 추가"
    :draggable="false"
    :closable="!isSubmitting"
    :style="{ width: '520px', maxWidth: 'calc(100vw - 32px)' }"
    @update:visible="handleVisible"
  >
    <form class="form" novalidate @submit.prevent="handleSubmit">
      <p class="hint">
        목록에 없는 기업을 추가하면 바로 기업 위키가 생겨요. 같은 기업이 이미 있으면 그 위키에 써
        주세요.
      </p>

      <div class="field">
        <label :for="FIELD_IDS.name">기업 이름</label>
        <InputText
          :id="FIELD_IDS.name"
          :disabled="isSubmitting"
          v-model="form.name"
          fluid
          autofocus
          autocomplete="off"
          :maxlength="NAME_MAX"
          placeholder="예: 우아한형제들"
          :invalid="Boolean(fieldErrors.name)"
          :aria-describedby="fieldErrors.name ? 'company-name-error' : undefined"
        />
        <span v-if="fieldErrors.name" id="company-name-error" class="error">
          {{ fieldErrors.name }}
        </span>
      </div>

      <div
        v-if="shownCandidates.length"
        class="candidates"
        :class="{ 'is-duplicated': duplicates.length }"
        role="status"
      >
        <p class="candidates-title">
          {{
            duplicates.length ? '이미 있는 기업이에요.' : '비슷한 기업이 있어요. 같은 기업인가요?'
          }}
        </p>
        <ul>
          <li v-for="candidate in shownCandidates" :key="candidate.id">
            <!-- 추가 요청 중에는 다른 기업으로 옮기지 않는다 (요청 결과를 볼 수 없게 된다) -->
            <span v-if="isSubmitting" class="candidate-name" aria-disabled="true">
              {{ candidate.name }}
            </span>
            <RouterLink
              v-else
              :to="{ name: 'company-detail', params: { id: String(candidate.id) } }"
              @click="emit('close')"
            >
              {{ candidate.name }}
            </RouterLink>
            <span v-if="candidate.aliases.length" class="candidate-aliases">
              {{ candidate.aliases.join(' · ') }}
            </span>
          </li>
        </ul>
      </div>

      <div class="field">
        <label :for="FIELD_IDS.aliases">
          다른 이름 <span>선택 · 쉼표로 나눠서 {{ ALIASES_MAX }}개까지</span>
        </label>
        <InputText
          :id="FIELD_IDS.aliases"
          :disabled="isSubmitting"
          v-model="form.aliases"
          fluid
          autocomplete="off"
          :maxlength="(ALIAS_MAX + 2) * ALIASES_MAX"
          placeholder="예: 배달의민족, Woowa Brothers"
          :invalid="Boolean(fieldErrors.aliases)"
          :aria-describedby="fieldErrors.aliases ? 'company-aliases-error' : 'company-aliases-hint'"
        />
        <span v-if="fieldErrors.aliases" id="company-aliases-error" class="error">
          {{ fieldErrors.aliases }}
        </span>
        <span v-else id="company-aliases-hint" class="sub">
          서비스 이름 · 영문 이름 · 옛 이름을 적으면 검색과 뉴스 연결에 쓰여요.
        </span>
      </div>

      <div class="field">
        <label :for="FIELD_IDS.industry">업종 <span>선택</span></label>
        <InputText
          :id="FIELD_IDS.industry"
          :disabled="isSubmitting"
          v-model="form.industry"
          fluid
          autocomplete="off"
          :maxlength="INDUSTRY_MAX"
          placeholder="예: 배달 플랫폼"
          :invalid="Boolean(fieldErrors.industry)"
          :aria-describedby="fieldErrors.industry ? 'company-industry-error' : undefined"
        />
        <span v-if="fieldErrors.industry" id="company-industry-error" class="error">
          {{ fieldErrors.industry }}
        </span>
      </div>

      <!-- 겹침은 위 후보 상자에서 알려 준다 -->
      <p v-if="submitError && !duplicates.length" class="error" role="alert">{{ submitError }}</p>

      <div class="actions">
        <Button
          type="button"
          label="취소"
          severity="secondary"
          variant="outlined"
          :disabled="isSubmitting"
          @click="emit('close')"
        />
        <Button type="submit" label="추가하기" :loading="isSubmitting" />
      </div>
    </form>
  </Dialog>
</template>

<style scoped>
.form {
  display: flex;
  flex-direction: column;
  gap: 16px;
  font-size: 14px;
  line-height: 20px;
}

.form p {
  margin: 0;
}

.hint,
.sub,
.field label span,
.candidate-aliases {
  color: var(--color-text-sub);
}

.sub {
  font-size: 12px;
  line-height: 16px;
}

.field {
  display: flex;
  flex-direction: column;
  gap: 6px;
  min-width: 0;
}

.field label {
  font-weight: 500;
}

.field label span {
  font-weight: 400;
}

.candidates {
  display: flex;
  flex-direction: column;
  gap: 6px;
  padding: 12px;
  border: 1px solid var(--color-border);
  border-radius: var(--radius-card);
  background: var(--color-surface-green);
}

.candidates.is-duplicated {
  border-color: var(--color-danger);
  background: var(--color-card);
}

.candidates-title {
  font-weight: 700;
}

.candidates.is-duplicated .candidates-title {
  color: var(--color-danger);
}

.candidates ul {
  display: flex;
  flex-direction: column;
  gap: 4px;
  margin: 0;
  padding: 0;
  list-style: none;
}

.candidates li {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}

.candidates a,
.candidate-name {
  color: var(--color-primary-strong);
  font-weight: 500;
}

.candidate-aliases {
  font-size: 13px;
}

.error {
  color: var(--color-danger);
}

.actions {
  display: flex;
  justify-content: flex-end;
  gap: 8px;
}
</style>
