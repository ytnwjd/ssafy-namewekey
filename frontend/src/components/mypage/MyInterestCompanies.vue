<!--
  마이페이지 관심 기업. 기업을 검색해서 담고, 뺀다. 바꿀 때마다 바로 저장한다.
  목록은 이 컴포넌트가 들고 있어서, 기본 정보 저장 응답이 늦게 와도 되돌아가지 않는다.
-->
<script setup>
import { X } from '@lucide/vue'
import AutoComplete from 'primevue/autocomplete'
import Button from 'primevue/button'
import { useToast } from 'primevue/usetoast'
import { computed, onUnmounted, ref } from 'vue'
import { RouterLink } from 'vue-router'

import { fetchCompanies } from '@/api/companies'
import { saveMyInterestCompanies } from '@/api/profiles'
import { Q_MAX } from '@/utils/companies'
import {
  idsWith,
  idsWithout,
  interestFailureMessage,
  MAX_INTEREST_COMPANIES,
  toCandidates,
} from '@/utils/interestCompanies'

const props = defineProps({
  /** 처음 불러온 관심 기업 [{ id, name, industry }] */
  companies: { type: Array, required: true },
})

const toast = useToast()

const items = ref([...props.companies])
const query = ref('')
const suggestions = ref([])
const searchError = ref('')
// 요청 중인 기업 id (0 = 없음). 한 번에 하나씩 보내 응답 순서가 꼬이지 않게 한다
const busy = ref(0)

const isFull = computed(() => items.value.length >= MAX_INTEREST_COMPANIES)

let controller = null

async function search({ query: value }) {
  controller?.abort()
  controller = new AbortController()
  searchError.value = ''

  const { signal } = controller

  try {
    const data = await fetchCompanies({ q: value.trim().slice(0, Q_MAX), signal })

    suggestions.value = toCandidates(data.results, items.value)
  } catch {
    if (signal.aborted) {
      return
    }
    suggestions.value = []
    searchError.value = '기업 목록을 불러오지 못했어요. 잠시 후 다시 검색해 주세요.'
  }
}

async function save(companyId, ids, message) {
  if (busy.value || ids === null) {
    return
  }

  busy.value = companyId

  try {
    const data = await saveMyInterestCompanies(ids)

    items.value = data.interestCompanies
    toast.add({ severity: 'success', summary: message, life: 3000 })
  } catch (failure) {
    toast.add({ severity: 'error', summary: interestFailureMessage(failure), life: 5000 })
  } finally {
    busy.value = 0
  }
}

function add({ value }) {
  query.value = ''
  save(value.id, idsWith(items.value, value), `${value.name}을(를) 관심 기업에 담았어요.`)
}

function remove(company) {
  save(company.id, idsWithout(items.value, company), `${company.name}을(를) 뺐어요.`)
}

onUnmounted(() => controller?.abort())
</script>

<template>
  <div class="interest-editor">
    <AutoComplete
      v-model="query"
      input-id="my-interest-company"
      :suggestions="suggestions"
      option-label="name"
      :placeholder="
        isFull ? `최대 ${MAX_INTEREST_COMPANIES}개까지 담았어요` : '관심 있는 기업을 검색하세요'
      "
      :min-length="1"
      :disabled="isFull || Boolean(busy)"
      aria-label="관심 기업 검색"
      fluid
      @complete="search"
      @option-select="add"
    >
      <template #option="{ option }">
        <span class="option">
          <span>{{ option.name }}</span>
          <span v-if="option.industry" class="industry">{{ option.industry }}</span>
        </span>
      </template>
      <template #empty>찾는 기업이 없어요.</template>
    </AutoComplete>

    <span v-if="searchError" class="field-error" role="alert">{{ searchError }}</span>
    <span class="hint">
      {{ MAX_INTEREST_COMPANIES }}개까지 담을 수 있어요. 목록에 없는 기업은
      <RouterLink :to="{ name: 'companies' }">기업 위키</RouterLink>에서 추가해 주세요.
    </span>

    <ul v-if="items.length" class="list">
      <li v-for="company in items" :key="company.id">
        <RouterLink :to="{ name: 'company-detail', params: { id: company.id } }" class="name">
          {{ company.name }}
        </RouterLink>
        <span v-if="company.industry" class="industry">{{ company.industry }}</span>
        <Button
          type="button"
          text
          severity="secondary"
          size="small"
          :aria-label="`${company.name} 빼기`"
          :loading="busy === company.id"
          :disabled="Boolean(busy)"
          @click="remove(company)"
        >
          <X :size="16" aria-hidden="true" />
        </Button>
      </li>
    </ul>
    <p v-else class="hint">아직 담은 기업이 없어요.</p>
  </div>
</template>

<style scoped>
.interest-editor {
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.option {
  display: flex;
  align-items: baseline;
  gap: 8px;
}

.list {
  display: flex;
  flex-direction: column;
  gap: 6px;
  margin: 0;
  padding: 0;
  list-style: none;
}

.list li {
  display: grid;
  grid-template-columns: auto minmax(0, 1fr) auto;
  align-items: center;
  gap: 8px;
}

.name {
  color: var(--color-text);
  font-weight: 600;
  text-decoration: none;
}

.name:hover {
  text-decoration: underline;
}

.industry {
  overflow: hidden;
  color: var(--color-text-sub);
  font-size: 12px;
  line-height: 16px;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.hint {
  margin: 0;
  color: var(--color-text-sub);
  font-size: 12px;
  line-height: 16px;
}

.field-error {
  color: var(--color-danger);
  font-size: 12px;
  line-height: 16px;
}
</style>
