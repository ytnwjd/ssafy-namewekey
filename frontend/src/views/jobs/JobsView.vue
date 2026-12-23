<script setup>
import { ref, onMounted, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { readJobsQuery, sameJobFilters, writeJobsQuery } from '@/utils/jobsNavigation'
import Button from 'primevue/button'
import Select from 'primevue/select'
import Paginator from 'primevue/paginator'
import ProgressSpinner from 'primevue/progressspinner'
import { useToast } from 'primevue/usetoast'

import { fetchJobRoles } from '@/api/profiles'
import { useJobs, PAGE_SIZE } from '@/composables/useJobs'
import { SCRAP_ORDERING_OPTIONS } from '@/utils/jobs'

import JobTabs from '@/components/jobs/JobTabs.vue'
import JobFilters from '@/components/jobs/JobFilters.vue'
import JobPostingCard from '@/components/jobs/JobPostingCard.vue'
import JobMatchReasons from '@/components/jobs/JobMatchReasons.vue'
import JobScrapMemo from '@/components/jobs/JobScrapMemo.vue'

const toast = useToast()
const jobRoles = ref([])

const {
  items,
  count,
  page,
  activeTab,
  filters,
  scrapOrdering,
  isLoading,
  isSubmitting,
  error,
  loadJobs,
  toggleScrap,
  saveMemo,
} = useJobs({
  onInvalidPage: recoverInvalidPage,
})

async function loadJobRoles() {
  try {
    jobRoles.value = await fetchJobRoles()
  } catch {
    toast.add({
      severity: 'warn',
      summary: '직무 목록 조회 실패',
      detail: '직무 필터를 불러오지 못했습니다.',
      life: 3000,
    })
  }
}

async function handleToggleScrap(job) {
  const wasScrapped = job.isScrapped

  try {
    const updated = await toggleScrap(job)
    if (!updated) return

    toast.add({
      severity: 'success',
      summary: wasScrapped ? '스크랩을 해제했습니다.' : '공고를 스크랩했습니다.',
      life: 2500,
    })
  } catch (err) {
    toast.add({
      severity: 'error',
      summary: '스크랩 처리 실패',
      detail: err.message,
      life: 3000,
    })
  }
}

async function handleSaveMemo(jobId, memo) {
  try {
    const saved = await saveMemo(jobId, memo)
    if (!saved) return

    toast.add({
      severity: 'success',
      summary: '메모를 저장했습니다.',
      life: 2500,
    })
  } catch (err) {
    toast.add({
      severity: 'error',
      summary: '메모 저장 실패',
      detail: err.message,
      life: 3000,
    })
  }
}

const route = useRoute()
const router = useRouter()

function navigateList(overrides, replace = false) {
  const state = {
    tab: activeTab.value,
    page: page.value,
    filters: filters.value,
    scrapOrdering: scrapOrdering.value,
    ...overrides,
  }
  const target = { name: 'jobs', query: writeJobsQuery(state) }
  if (router.resolve(target).fullPath === route.fullPath) return
  return replace ? router.replace(target) : router.push(target)
}

function recoverInvalidPage() {
  if (route.name !== 'jobs') return
  return navigateList({ page: 1 }, true)
}

function selectTab(tab) {
  if (activeTab.value === tab) return
  return navigateList({ tab, page: 1 })
}

function applyFilters(values) {
  return navigateList({ filters: { ...filters.value, ...values }, page: 1 })
}

function changeScrapOrdering(ordering) {
  return navigateList({ scrapOrdering: ordering, page: 1 })
}

function goToPage(nextPage) {
  return navigateList({ page: nextPage })
}

watch(
  () => route.fullPath,
  async () => {
    if (route.name !== 'jobs') return
    const state = readJobsQuery(route.query)

    if (activeTab.value !== state.tab) {
      items.value = []
      count.value = 0
    }

    activeTab.value = state.tab
    page.value = state.page
    if (!sameJobFilters(filters.value, state.filters)) {
      filters.value = state.filters
    }
    scrapOrdering.value = state.scrapOrdering
    await loadJobs()
  },
  { immediate: true },
)

onMounted(loadJobRoles)
</script>

<template>
  <main class="jobs-page">
    <header class="page-heading">
      <h1>채용 공고</h1>
      <p>나의 기술과 관심 직무에 맞는 채용 공고를 찾아보세요.</p>
    </header>

    <JobTabs :model-value="activeTab" @update:model-value="selectTab" />

    <JobFilters
      v-show="activeTab !== 'scraps'"
      :model-value="filters"
      :job-roles="jobRoles"
      :is-recommended="activeTab === 'recommended'"
      @apply="applyFilters"
    />

    <div class="result-heading">
      <span class="result-count">
        총 <strong>{{ count }}</strong>건
      </span>

      <Select
        v-if="activeTab === 'scraps'"
        :model-value="scrapOrdering"
        :options="SCRAP_ORDERING_OPTIONS"
        option-label="label"
        option-value="value"
        aria-label="스크랩 정렬 기준"
        @update:model-value="changeScrapOrdering"
      />
    </div>

    <div v-if="isLoading" class="page-state" role="status">
      <ProgressSpinner style="width: 36px; height: 36px" />
      <p>채용 공고를 불러오는 중입니다.</p>
    </div>

    <div v-else-if="error" class="page-state" role="alert">
      <p>{{ error.message || '공고를 불러오지 못했습니다.' }}</p>

      <Button label="다시 시도" outlined @click="loadJobs" />
    </div>

    <div v-else-if="items.length === 0" class="page-state">
      <p v-if="activeTab === 'scraps'">아직 스크랩한 채용 공고가 없습니다.</p>

      <p v-else-if="activeTab === 'recommended'">추천할 채용 공고가 없습니다.</p>

      <p v-else>검색 조건에 해당하는 채용 공고가 없습니다.</p>
    </div>

    <template v-else>
      <div class="job-grid">
        <JobPostingCard
          v-for="job in items"
          :key="job.id"
          :job="job"
          :is-submitting="isSubmitting"
          @toggle-scrap="handleToggleScrap"
        >
          <JobMatchReasons v-if="activeTab === 'recommended'" :job="job" />

          <JobScrapMemo
            v-if="activeTab === 'scraps'"
            :memo="job.memo"
            :is-submitting="isSubmitting"
            @save="handleSaveMemo(job.id, $event)"
          />
        </JobPostingCard>
      </div>

      <Paginator
        v-if="count > PAGE_SIZE"
        :first="(page - 1) * PAGE_SIZE"
        :rows="PAGE_SIZE"
        :total-records="count"
        @page="goToPage($event.page + 1)"
      />
    </template>
  </main>
</template>

<style scoped>
.jobs-page {
  display: flex;
  flex-direction: column;
  gap: 24px;
  width: 100%;
  max-width: 1200px;
  margin: 0 auto;
}

.page-heading {
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.page-heading h1 {
  margin: 0;
  color: var(--color-text);
  font-size: 24px;
  font-weight: 700;
  line-height: 32px;
}

.page-heading p {
  margin: 0;
  color: var(--color-text-sub);
  font-size: 15px;
  line-height: 24px;
}

.result-heading {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 12px;
}

.result-count {
  color: var(--color-text-sub);
  font-size: 14px;
  font-variant-numeric: tabular-nums;
}

.result-count strong {
  color: var(--color-primary-strong);
}

.job-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 16px;
}

.page-state {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 16px;
  min-height: 240px;
  padding: 24px;
  color: var(--color-text-sub);
  text-align: center;
}

@media (max-width: 768px) {
  .job-grid {
    grid-template-columns: 1fr;
  }
}
</style>
