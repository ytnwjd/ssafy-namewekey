<script setup>
import { computed } from 'vue'
import { Star, ChevronRight, MapPin } from '@lucide/vue'
import Button from 'primevue/button'
import { RouterLink, useRoute } from 'vue-router'

import BaseBadge from '@/components/common/BaseBadge.vue'
import BaseCard from '@/components/common/BaseCard.vue'
import BaseTag from '@/components/common/BaseTag.vue'
import { careerLabel, deadlineLabel, hasMatchScore, normalizeJobInfo } from '@/utils/jobs'

const route = useRoute()

const props = defineProps({
  tab: { type: String, default: 'all' },
  job: {
    type: Object,
    required: true,
  },
  isSubmitting: {
    type: Boolean,
    default: false,
  },
})

const metadata = computed(() => {
  const job = props.job

  return {
    location: normalizeJobInfo(job.location),
    career: careerLabel(job.careerType, ''),
    salary: normalizeJobInfo(job.salaryText),
  }
})

const hasMetadata = computed(() => Object.values(metadata.value).some(Boolean))

defineEmits(['toggle-scrap'])
</script>

<template>
  <BaseCard as="article" interactive>
    <div class="card-heading">
      <span class="company">
        {{ job.company?.name || job.companyNameRaw || job.companyName }}
      </span>

      <div class="actions">
        <BaseBadge v-if="hasMatchScore(job)" variant="green">
          <span class="match-score">매칭 {{ job.matchScore }}점</span>
        </BaseBadge>

        <Button
          type="button"
          text
          rounded
          :disabled="isSubmitting"
          :aria-pressed="job.isScrapped"
          :aria-label="`${job.title} ${job.isScrapped ? '스크랩 해제' : '스크랩 등록'}`"
          @click="$emit('toggle-scrap', job)"
        >
          <Star
            :size="20"
            class="scrap-icon"
            :class="{ 'is-scrapped': job.isScrapped }"
            aria-hidden="true"
          />
        </Button>
      </div>
    </div>

    <h2 class="title">
      <RouterLink
        :to="{ name: 'job-detail', params: { id: job.id }, query: { ...route.query } }"
      >
        {{ job.title }}
      </RouterLink>
    </h2>

    <div v-if="hasMetadata" class="metadata">
      <span v-if="metadata.location" class="location">
        <MapPin :size="16" aria-hidden="true" />
        {{ metadata.location }}
      </span>

      <span v-if="metadata.career">{{ metadata.career }}</span>

      <span v-if="metadata.salary">{{ metadata.salary }}</span>
    </div>

    <div v-if="job.keywords?.length" class="skills">
      <BaseTag v-for="keyword in job.keywords" :key="keyword" :label="keyword" />
    </div>

    <slot />

    <footer class="card-footer">
      <span class="deadline">
        {{ deadlineLabel(job) }}
      </span>

      <RouterLink
        class="detail-link"
        :to="{ name: 'job-detail', params: { id: job.id }, query: { ...route.query } }"
      >
        상세 보기
        <ChevronRight :size="16" aria-hidden="true" />
      </RouterLink>
    </footer>
  </BaseCard>
</template>

<style scoped>
.card-heading,
.actions,
.metadata,
.location,
.card-footer,
.detail-link {
  display: flex;
  align-items: center;
}

.card-heading {
  justify-content: space-between;
  gap: 12px;
}

.company {
  min-width: 0;
  color: var(--color-text-sub);
  font-size: 14px;
  line-height: 20px;
  overflow-wrap: anywhere;
}

.actions {
  flex-shrink: 0;
  gap: 8px;
}

.match-score {
  font-variant-numeric: tabular-nums;
}

.scrap-icon {
  color: var(--color-text-sub);
  fill: none;
  transition:
    color 0.15s ease,
    fill 0.15s ease;
}

.scrap-icon.is-scrapped {
  color: var(--color-highlight);
  fill: var(--color-highlight);
}

.title {
  margin: 0;
  font-size: 16px;
  font-weight: 600;
  line-height: 24px;
  overflow-wrap: anywhere;
}

.title a {
  color: var(--color-text);
  text-decoration: none;
}

.title a:hover {
  text-decoration: underline;
}

.metadata {
  flex-wrap: wrap;
  gap: 12px;
  color: var(--color-text-sub);
  font-size: 14px;
  line-height: 20px;
}

.location {
  gap: 4px;
}

.skills {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}

.card-footer {
  justify-content: space-between;
  gap: 12px;
  padding-top: 12px;
  border-top: 1px solid var(--color-border);
  font-size: 12px;
  line-height: 16px;
}

.deadline {
  color: var(--color-text-sub);
  font-weight: 500;
  font-variant-numeric: tabular-nums;
}

.detail-link {
  flex-shrink: 0;
  gap: 4px;
  color: var(--color-primary-strong);
  font-size: 14px;
  font-weight: 600;
  line-height: 20px;
  text-decoration: none;
}

.detail-link:hover {
  text-decoration: underline;
}
</style>
