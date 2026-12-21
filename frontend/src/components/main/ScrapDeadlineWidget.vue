<!-- 스크랩 마감 임박. 내가 스크랩한 공고 중 마감이 가까운 순, 3일 이하로 남으면 강조한다. -->
<script setup>
import { computed } from 'vue'
import { RouterLink } from 'vue-router'

import { fetchJobScraps } from '@/api/jobs'
import BaseCard from '@/components/common/BaseCard.vue'
import WidgetState from '@/components/main/WidgetState.vue'
import { useWidgetData } from '@/composables/useWidgetData'
import { URGENT_DAYS, dDayLabel, loadUpcomingScraps } from '@/utils/main'

const { data, isLoading, error, reload } = useWidgetData((signal) =>
  loadUpcomingScraps((page, pageSize) =>
    fetchJobScraps({ ordering: 'deadline_at', page, page_size: pageSize }, { signal }),
  ),
)
const jobs = computed(() => data.value ?? [])
</script>

<template>
  <BaseCard as="section" title="스크랩 마감 임박" title-tag="h2">
    <template #actions>
      <RouterLink :to="{ name: 'jobs', query: { tab: 'scraps' } }" class="more">
        내 스크랩 보기
      </RouterLink>
    </template>
    <WidgetState
      :is-loading="isLoading"
      :error="error"
      :is-empty="!jobs.length"
      empty-text="마감이 다가오는 스크랩 공고가 없어요."
      @retry="reload"
    >
      <ul class="list">
        <li v-for="job in jobs" :key="job.id">
          <RouterLink
            :to="{ name: 'job-detail', params: { id: String(job.id) }, query: { tab: 'scraps' } }"
          >
            <span class="badge" :class="{ 'is-urgent': job.daysLeft <= URGENT_DAYS }">
              {{ dDayLabel(job.daysLeft) }}
            </span>
            <span class="text">
              <span class="title">{{ job.title }}</span>
              <span class="company">{{ job.companyName }}</span>
            </span>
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

.list {
  display: flex;
  flex-direction: column;
  gap: 10px;
  margin: 0;
  padding: 0;
  list-style: none;
}

.list a {
  display: flex;
  align-items: center;
  gap: 10px;
  color: var(--color-text);
  text-decoration: none;
}

.badge {
  flex: none;
  min-width: 52px;
  padding: 2px 8px;
  border-radius: var(--radius-pill);
  background: var(--color-surface-green);
  color: var(--color-primary);
  font-size: 12px;
  line-height: 16px;
  font-weight: 700;
  text-align: center;
}

.badge.is-urgent {
  background: var(--color-highlight);
  color: var(--color-text);
}

.text {
  display: flex;
  flex-direction: column;
  min-width: 0;
}

.title {
  overflow: hidden;
  font-size: 14px;
  line-height: 20px;
  font-weight: 500;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.list a:hover .title {
  text-decoration: underline;
}

.company {
  color: var(--color-text-sub);
  font-size: 12px;
  line-height: 16px;
}
</style>
