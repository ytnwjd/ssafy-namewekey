<!-- 나에게 맞는 공고. 매칭 점수 상위 공고 3개 (채용 추천 API를 그대로 쓴다). -->
<script setup>
import { computed } from 'vue'
import { RouterLink } from 'vue-router'

import { fetchJobRecommendations } from '@/api/jobs'
import BaseCard from '@/components/common/BaseCard.vue'
import WidgetState from '@/components/main/WidgetState.vue'
import { useWidgetData } from '@/composables/useWidgetData'
import { deadlineLabel, hasMatchScore, joinJobInfo } from '@/utils/jobs'

const JOB_LIMIT = 3

const { data, isLoading, error, reload } = useWidgetData((signal) =>
  fetchJobRecommendations({ ordering: 'match', page_size: JOB_LIMIT }, { signal }),
)
const jobs = computed(() => (data.value?.results ?? []).slice(0, JOB_LIMIT))

function jobMetadata(job) {
  return joinJobInfo([job.location, deadlineLabel(job, '')])
}
</script>

<template>
  <BaseCard as="section" title="나에게 맞는 공고" title-tag="h2">
    <template #actions>
      <RouterLink :to="{ name: 'jobs', query: { tab: 'recommended' } }" class="more"
        >추천 공고 더 보기</RouterLink
      >
    </template>

    <WidgetState
      :is-loading="isLoading"
      :error="error"
      :is-empty="!jobs.length"
      empty-text="추천할 공고가 아직 없어요. 마이페이지에서 희망 직군과 보유 기술을 채워 보세요."
      @retry="reload"
    >
      <ul class="jobs">
        <li v-for="job in jobs" :key="job.id">
          <RouterLink
            :to="{
              name: 'job-detail',
              params: { id: String(job.id) },
              query: { tab: 'recommended' },
            }"
          >
            <span class="top">
              <span class="company">{{ job.companyName }}</span>
              <span v-if="hasMatchScore(job)" class="score">매칭 {{ job.matchScore }}점</span>
            </span>
            <span class="title">{{ job.title }}</span>
            <span v-if="jobMetadata(job)" class="meta">{{ jobMetadata(job) }}</span>
          </RouterLink>
        </li>
      </ul>
    </WidgetState>
  </BaseCard>
</template>

<style scoped>
.more {
  color: var(--color-text-sub);
  font-size: 12px;
}

.jobs {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(200px, 1fr));
  gap: 12px;
  margin: 0;
  padding: 0;
  list-style: none;
}

.jobs a {
  display: flex;
  flex-direction: column;
  gap: 8px;
  height: 100%;
  box-sizing: border-box;
  padding: 16px;
  border: 1px solid var(--color-border);
  border-radius: 12px;
  color: var(--color-text);
  text-decoration: none;
}

.jobs a:hover {
  border-color: var(--color-primary);
}

.top {
  display: flex;
  justify-content: space-between;
  gap: 8px;
}

.company,
.meta {
  color: var(--color-text-sub);
  font-size: 12px;
  line-height: 16px;
}

.score {
  flex: none;
  padding: 2px 8px;
  border-radius: var(--radius-pill);
  background: var(--color-primary-light);
  color: var(--color-primary);
  font-size: 12px;
  line-height: 16px;
  font-weight: 700;
}

.title {
  font-size: 15px;
  line-height: 22px;
  font-weight: 700;
}
</style>
