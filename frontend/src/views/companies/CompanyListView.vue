<!-- 기업 위키 첫 화면. 숨기지 않은 기업을 카드로 보여 준다. 이름 · 별칭으로 찾고 이름순 · 최근 편집순으로 본다.
     목록에 없는 기업은 누구나 추가할 수 있다. -->
<script setup>
import { Plus, Search } from '@lucide/vue'
import Button from 'primevue/button'
import InputText from 'primevue/inputtext'
import Paginator from 'primevue/paginator'
import Select from 'primevue/select'
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import { RouterLink, useRoute, useRouter } from 'vue-router'

import { fetchCompanies } from '@/api/companies'
import BaseBadge from '@/components/common/BaseBadge.vue'
import CompanyCreateDialog from '@/components/companies/CompanyCreateDialog.vue'
import {
  companyAliases,
  companyInitial,
  ORDERING_OPTIONS,
  PAGE_SIZE,
  parseCompanyQuery,
  Q_MAX,
  toCompanyQuery,
} from '@/utils/companies'
import { formatDateTime, formatRelative } from '@/utils/date'

const route = useRoute()
const router = useRouter()

const items = ref([])
const count = ref(0)
const isLoading = ref(false)
const error = ref(null)

// 검색어 · 정렬 · 페이지는 주소(?q=&ordering=&page=)가 기준이다. 새로고침 · 뒤로 가기에도 같은 목록을 본다
const filters = computed(() => parseCompanyQuery(route.query))
const searchText = ref(filters.value.q)
// 기업 추가 창. 검색해도 없을 때 열면 검색어를 이름 칸에 미리 넣는다
const createName = ref(null)

let controller = null

async function load() {
  // 빠르게 검색을 바꾸면 이전 요청을 끊어 늦게 온 옛 결과가 덮어쓰지 않게 한다
  controller?.abort()
  controller = new AbortController()
  const { signal } = controller

  isLoading.value = true
  error.value = null

  try {
    const data = await fetchCompanies({ ...filters.value, signal })
    items.value = data.results
    count.value = data.count
  } catch (failure) {
    // 일부러 끊은 요청은 에러로 보여 주지 않는다
    if (signal.aborted) {
      return
    }

    // 검색 결과가 줄어 지금 페이지가 없어졌으면 첫 페이지로
    if (failure.status === 404 && filters.value.page > 1) {
      goTo({ page: 1 })
      return
    }

    items.value = []
    count.value = 0
    error.value = failure
  } finally {
    if (!signal.aborted) {
      isLoading.value = false
    }
  }
}

/** 조건을 주소에 남긴다. 주소가 바뀌면 다시 불러온다. */
function goTo(changes) {
  router.replace({ query: toCompanyQuery({ ...filters.value, ...changes }) })
}

function search() {
  goTo({ q: searchText.value, page: 1 })
}

// 주소가 바뀌면(검색 · 정렬 · 페이지 이동 · 뒤로 가기) 입력칸을 맞추고 다시 불러온다
watch(
  () => route.query,
  () => {
    searchText.value = filters.value.q
    load()
  },
  { immediate: true },
)

function openCreate(name = '') {
  createName.value = name
}

/** 추가한 기업의 위키로 간다. */
function handleCreated(company) {
  createName.value = null
  router.push({ name: 'company-detail', params: { id: String(company.id) } })
}

onBeforeUnmount(() => controller?.abort())
</script>

<template>
  <section class="page">
    <div class="heading">
      <div>
        <h1>기업 위키</h1>
        <p>함께 채우는 기업 분석 문서예요. 기업 개요부터 면접 후기까지 아는 만큼 더해 주세요.</p>
      </div>
      <Button label="기업 추가" @click="openCreate()">
        <template #icon><Plus :size="16" aria-hidden="true" /></template>
      </Button>
    </div>

    <div class="toolbar">
      <form class="search" role="search" @submit.prevent="search">
        <Search :size="16" class="search-icon" aria-hidden="true" />
        <InputText
          v-model="searchText"
          type="search"
          :maxlength="Q_MAX"
          placeholder="기업 이름 · 별칭으로 찾기"
          aria-label="기업 이름 · 별칭으로 찾기"
        />
        <Button type="submit" label="찾기" severity="secondary" variant="outlined" />
      </form>
      <Select
        :model-value="filters.ordering"
        :options="ORDERING_OPTIONS"
        option-label="label"
        option-value="value"
        aria-label="정렬"
        @update:model-value="goTo({ ordering: $event, page: 1 })"
      />
    </div>

    <p v-if="!error" class="count" role="status">
      {{ isLoading ? '불러오는 중이에요.' : `기업 ${count.toLocaleString()}곳` }}
    </p>

    <div v-if="error" class="message" role="alert">
      <p>{{ error.message }}</p>
      <Button label="다시 시도" @click="load" />
    </div>

    <div v-else-if="!items.length && !isLoading" class="message">
      <p>
        {{ filters.q ? `"${filters.q}"(으)로 찾은 기업이 없어요.` : '아직 등록된 기업이 없어요.' }}
      </p>
      <Button
        :label="filters.q ? `${filters.q} 추가하기` : '기업 추가'"
        severity="secondary"
        @click="openCreate(filters.q)"
      />
    </div>

    <ul v-else-if="items.length" class="grid" :aria-busy="isLoading">
      <li v-for="item in items" :key="item.id">
        <RouterLink
          :to="{ name: 'company-detail', params: { id: String(item.id) } }"
          class="card"
          :aria-label="`${item.name} 기업 위키`"
        >
          <div class="card-top">
            <div class="logo" aria-hidden="true">
              <img v-if="item.logoImage" :src="item.logoImage" alt="" />
              <span v-else>{{ companyInitial(item.name) }}</span>
            </div>
            <div class="who">
              <p class="name">{{ item.name }}</p>
              <p v-if="item.industry" class="industry">{{ item.industry }}</p>
            </div>
            <BaseBadge v-if="item.isFeatured" variant="green" class="featured">주요 기업</BaseBadge>
          </div>

          <p v-if="item.aliases.length" class="aliases">
            <span class="sr-only">다른 이름: </span>
            {{ companyAliases(item.aliases).shown.join(' · ') }}
            <span v-if="companyAliases(item.aliases).rest" class="more">
              +{{ companyAliases(item.aliases).rest }}
            </span>
          </p>

          <p class="meta">
            <template v-if="item.lastEditedAt">
              <time :datetime="item.lastEditedAt" :title="formatDateTime(item.lastEditedAt)">
                {{ formatRelative(item.lastEditedAt) }}
              </time>
              <span>고침</span>
              <span aria-hidden="true">·</span>
              <span>편집 {{ item.wikiEditCount.toLocaleString() }}</span>
            </template>
            <span v-else>아직 편집 기록이 없어요. 아는 내용을 더해 주세요.</span>
            <template v-if="item.recentNewsCount">
              <span aria-hidden="true">·</span>
              <span>최근 7일 기사 {{ item.recentNewsCount.toLocaleString() }}</span>
            </template>
          </p>
        </RouterLink>
      </li>
    </ul>

    <Paginator
      v-if="count > PAGE_SIZE"
      :first="(filters.page - 1) * PAGE_SIZE"
      :rows="PAGE_SIZE"
      :total-records="count"
      @page="goTo({ page: $event.page + 1 })"
    />

    <CompanyCreateDialog
      v-if="createName !== null"
      :initial-name="createName"
      @close="createName = null"
      @created="handleCreated"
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

.page p {
  margin: 0;
}

h1 {
  margin: 0 0 4px;
  font-size: 24px;
  line-height: 32px;
  font-weight: 700;
}

.heading {
  display: flex;
  flex-wrap: wrap;
  align-items: flex-end;
  justify-content: space-between;
  gap: 16px;
}

.heading p,
.count,
.meta,
.industry,
.aliases {
  color: var(--color-text-sub);
}

.toolbar {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}

.search {
  position: relative;
  display: flex;
  flex: 1;
  gap: 8px;
  max-width: 420px;
}

.search :deep(input) {
  flex: 1;
  min-width: 0;
  padding-left: 34px;
}

.search-icon {
  position: absolute;
  top: 50%;
  left: 12px;
  transform: translateY(-50%);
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

.grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(240px, 1fr));
  gap: 12px;
  margin: 0;
  padding: 0;
  list-style: none;
}

.grid[aria-busy='true'] {
  opacity: 0.5;
}

.grid > li {
  display: flex;
}

.card {
  display: flex;
  flex: 1;
  flex-direction: column;
  gap: 10px;
  padding: 16px;
  border: 1px solid var(--color-border);
  border-radius: var(--radius-card);
  background: var(--color-card);
  box-shadow: var(--shadow-card);
  color: var(--color-text);
  text-decoration: none;
  transition:
    border-color 0.15s,
    box-shadow 0.15s;
}

.card:hover {
  border-color: var(--color-primary-light);
  box-shadow: var(--shadow-pop);
}

.card:focus-visible {
  outline: 2px solid var(--color-primary-strong);
  outline-offset: 2px;
}

.card-top {
  display: flex;
  align-items: center;
  gap: 12px;
}

.logo {
  display: flex;
  flex: none;
  align-items: center;
  justify-content: center;
  width: 44px;
  height: 44px;
  overflow: hidden;
  border-radius: 10px;
  background: var(--color-surface-green);
  color: var(--color-primary-strong);
  font-size: 18px;
  font-weight: 700;
}

.logo img {
  width: 100%;
  height: 100%;
  object-fit: contain;
}

.who {
  flex: 1;
  min-width: 0;
}

.name {
  overflow: hidden;
  font-size: 16px;
  line-height: 24px;
  font-weight: 700;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.industry {
  font-size: 13px;
}

.featured {
  flex: none;
  align-self: flex-start;
}

.aliases {
  overflow-wrap: anywhere;
  font-size: 13px;
}

.more {
  margin-left: 2px;
}

.meta {
  display: flex;
  flex-wrap: wrap;
  gap: 4px;
  margin-top: auto;
  font-size: 13px;
}

.sr-only {
  position: absolute;
  width: 1px;
  height: 1px;
  overflow: hidden;
  clip: rect(0 0 0 0);
  white-space: nowrap;
}
</style>
