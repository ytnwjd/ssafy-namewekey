<script setup>
import { computed, ref, watch, onScopeDispose } from 'vue'
import { useRoute, RouterLink } from 'vue-router'
import { ArrowLeft, Star, ExternalLink } from '@lucide/vue'
import Button from 'primevue/button'
import ProgressSpinner from 'primevue/progressspinner'
import { useToast } from 'primevue/usetoast'

import BaseCard from '@/components/common/BaseCard.vue'
import BaseBadge from '@/components/common/BaseBadge.vue'
import BaseTag from '@/components/common/BaseTag.vue'
import JobMatchReasons from '@/components/jobs/JobMatchReasons.vue'

import { fetchJobPosting, createJobScrap, deleteJobScrap } from '@/api/jobs'

import { careerLabel, deadlineLabel, hasMatchScore, normalizeJobInfo } from '@/utils/jobs'

import { formatDate } from '@/utils/date'
import { readJobsQuery, writeJobsQuery } from '@/utils/jobsNavigation'

const route = useRoute()
const toast = useToast()

const job = ref(null)
const isLoading = ref(false)
const isSubmitting = ref(false)
const error = ref(null)

let controller = null
let requestId = 0
let disposed = false

const externalUrl = computed(() => {
  if (!job.value?.url) return null

  try {
    const url = new URL(job.value.url)

    return ['http:', 'https:'].includes(url.protocol) ? url.href : null
  } catch {
    return null
  }
})

async function loadJob() {
  if (disposed) return

  controller?.abort()
  controller = new AbortController()

  const currentRequest = ++requestId

  job.value = null
  error.value = null
  isLoading.value = true

  try {
    const result = await fetchJobPosting(route.params.id, {
      signal: controller.signal,
    })

    if (disposed || currentRequest !== requestId) return

    job.value = {
      ...result,
      matchScore: result.matchScore ?? result.score ?? null,
    }
  } catch (err) {
    if (disposed || currentRequest !== requestId) return
    if (err.code === 'REQUEST_CANCELED') return

    error.value = err
  } finally {
    if (!disposed && currentRequest === requestId) {
      isLoading.value = false
    }
  }
}

async function toggleScrap() {
  if (!job.value || isSubmitting.value) return

  const jobId = job.value.id
  const wasScrapped = job.value.isScrapped

  isSubmitting.value = true

  try {
    if (wasScrapped) {
      await deleteJobScrap(jobId)
    } else {
      await createJobScrap(jobId)
    }

    if (disposed || job.value?.id !== jobId) return

    job.value = {
      ...job.value,
      isScrapped: !wasScrapped,
    }

    toast.add({
      severity: 'success',
      summary: wasScrapped ? '스크랩을 해제했습니다.' : '공고를 스크랩했습니다.',
      life: 2500,
    })
  } catch (err) {
    if (disposed) return

    toast.add({
      severity: 'error',
      summary: '스크랩 처리 실패',
      detail: err.message,
      life: 3000,
    })
  } finally {
    isSubmitting.value = false
  }
}

watch(() => route.params.id, loadJob, { immediate: true })

onScopeDispose(() => {
  disposed = true
  requestId += 1
  controller?.abort()
})
</script>

<template>
  <main class="job-detail-page">
    <RouterLink
      :to="{
        name: 'jobs',
        query: writeJobsQuery(readJobsQuery(route.query)),
      }"
      class="back-link"
    >
      <ArrowLeft :size="18" aria-hidden="true" />
      채용 공고 목록
    </RouterLink>

    <div v-if="isLoading" class="page-state" role="status">
      <ProgressSpinner style="width: 36px; height: 36px" />
      <p>채용 공고를 불러오는 중입니다.</p>
    </div>

    <div v-else-if="error" class="page-state" role="alert">
      <p>{{ error.message || '채용 공고를 불러오지 못했습니다.' }}</p>
      <Button label="다시 시도" outlined @click="loadJob" />
    </div>

    <template v-else-if="job">
      <BaseCard as="section">
        <div class="heading">
          <div class="heading-text">
            <p class="company">
              {{ job.company?.name || job.companyNameRaw || job.companyName }}
            </p>

            <h1>{{ job.title }}</h1>
          </div>

          <Button
            type="button"
            text
            rounded
            :disabled="isSubmitting"
            :aria-pressed="job.isScrapped"
            :aria-label="job.isScrapped ? '스크랩 해제' : '스크랩 등록'"
            @click="toggleScrap"
          >
            <Star
              :size="24"
              class="scrap-icon"
              :class="{ 'is-scrapped': job.isScrapped }"
              aria-hidden="true"
            />
          </Button>
        </div>

        <div class="badges">
          <BaseBadge v-if="hasMatchScore(job)" variant="green">
            <span class="num">매칭 {{ job.matchScore }}점</span>
          </BaseBadge>

          <BaseBadge variant="neutral">
            {{ deadlineLabel(job) }}
          </BaseBadge>
        </div>

        <dl class="job-info">
          <div>
            <dt>근무 지역</dt>
            <dd>{{ normalizeJobInfo(job.location) || '미기재' }}</dd>
          </div>

          <div>
            <dt>경력</dt>
            <dd>{{ careerLabel(job.careerType) }}</dd>
          </div>

          <div>
            <dt>고용 형태</dt>
            <dd>{{ normalizeJobInfo(job.employmentType) || '미기재' }}</dd>
          </div>

          <div>
            <dt>학력</dt>
            <dd>{{ normalizeJobInfo(job.education) || '미기재' }}</dd>
          </div>

          <div>
            <dt>급여</dt>
            <dd>{{ normalizeJobInfo(job.salaryText) || '미기재' }}</dd>
          </div>

          <div>
            <dt>등록일</dt>
            <dd>{{ formatDate(normalizeJobInfo(job.postedAt)) || '미기재' }}</dd>
          </div>

          <div>
            <dt>마감일</dt>
            <dd>{{ deadlineLabel(job) }}</dd>
          </div>
        </dl>

        <a
          v-if="externalUrl"
          :href="externalUrl"
          target="_blank"
          rel="noopener noreferrer"
          class="external-link"
        >
          원본 채용 공고 보기
          <ExternalLink :size="16" aria-hidden="true" />
        </a>
      </BaseCard>

      <BaseCard v-if="hasMatchScore(job)" title="나와의 매칭">
        <JobMatchReasons :job="job" />
      </BaseCard>

      <BaseCard title="요구 기술">
        <div v-if="job.requiredSkills?.length" class="skills">
          <div
            v-for="skill in job.requiredSkills.filter((item) => item.alternativeGroup == null)"
            :key="skill.slug"
            class="skill-item"
          >
            <BaseTag :label="skill.name || skill.slug" />

            <BaseBadge v-if="skill.isRequired" variant="green"> 필수 </BaseBadge>
          </div>
          <div
            v-for="group in job.alternativeSkillGroups"
            :key="'group-' + group.id"
            class="skill-item"
          >
            <BaseTag :label="group.names.join(' 또는 ')" />
            <BaseBadge :variant="group.isRequired ? 'green' : 'neutral'">
              {{ group.isRequired ? '필수 중 하나' : '우대 중 하나' }}
            </BaseBadge>
          </div>
        </div>

        <div v-else-if="job.keywords?.length" class="skills">
          <BaseTag v-for="keyword in job.keywords" :key="keyword" :label="keyword" />
        </div>

        <p v-else class="empty-text">등록된 기술 정보가 없습니다.</p>
      </BaseCard>

      <BaseCard title="채용 공고 상세">
        <p v-if="job.description" class="description">
          {{ job.description }}
        </p>

        <p v-else class="empty-text">상세 내용은 원본 채용 공고에서 확인해 주세요.</p>
      </BaseCard>
    </template>
  </main>
</template>

<style scoped>
.job-detail-page {
  display: flex;
  flex-direction: column;
  gap: 24px;
  width: 100%;
  max-width: 1200px;
  margin: 0 auto;
}

.back-link {
  display: inline-flex;
  align-items: center;
  align-self: flex-start;
  gap: 8px;
  color: var(--color-primary-strong);
  font-size: 14px;
  font-weight: 600;
  text-decoration: none;
}

.back-link:hover {
  text-decoration: underline;
}

.heading {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 16px;
}

.heading-text {
  min-width: 0;
}

.company {
  margin: 0 0 8px;
  color: var(--color-text-sub);
  font-size: 14px;
  line-height: 20px;
}

.heading h1 {
  margin: 0;
  color: var(--color-text);
  font-size: 24px;
  font-weight: 700;
  line-height: 32px;
  overflow-wrap: anywhere;
}

.scrap-icon {
  color: var(--color-text-sub);
  fill: none;
}

.scrap-icon.is-scrapped {
  color: var(--color-highlight);
  fill: var(--color-highlight);
}

.badges,
.skills,
.skill-item {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
}

.job-info {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 16px;
  margin: 0;
  padding: 16px 0;
  border-top: 1px solid var(--color-border);
  border-bottom: 1px solid var(--color-border);
}

.job-info > div {
  display: flex;
  flex-direction: column;
  gap: 4px;
}

.job-info dt {
  color: var(--color-text-sub);
  font-size: 12px;
  font-weight: 500;
  line-height: 16px;
}

.job-info dd {
  margin: 0;
  color: var(--color-text);
  font-size: 14px;
  line-height: 20px;
  overflow-wrap: anywhere;
}

.external-link {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 8px;
  align-self: flex-start;
  padding: 12px 16px;
  border-radius: var(--radius-control);
  background: var(--color-primary);
  color: #fff;
  font-size: 14px;
  font-weight: 600;
  text-decoration: none;
}

.external-link:hover {
  background: var(--color-primary-strong);
}

.description {
  margin: 0;
  color: var(--color-text);
  font-size: 15px;
  line-height: 24px;
  white-space: pre-wrap;
  overflow-wrap: anywhere;
}

.empty-text {
  margin: 0;
  color: var(--color-text-sub);
  font-size: 14px;
  line-height: 20px;
}

.page-state {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 16px;
  min-height: 240px;
  color: var(--color-text-sub);
  text-align: center;
}

@media (max-width: 480px) {
  .job-info {
    grid-template-columns: 1fr;
  }
}
</style>
