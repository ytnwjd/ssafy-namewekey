<script setup>
import { Bookmark, ChevronRight, MapPin } from '@lucide/vue'
import Button from 'primevue/button'
import { RouterLink } from 'vue-router'

import BaseBadge from '@/components/common/BaseBadge.vue'
import BaseCard from '@/components/common/BaseCard.vue'
import BaseTag from '@/components/common/BaseTag.vue'
import { careerLabel, deadlineLabel, hasMatchScore } from '@/utils/jobs'

defineProps({
  job: {
    type: Object,
    required: true,
  },
  isSubmitting: {
    type: Boolean,
    default: false,
  },
})

defineEmits(['toggle-scrap'])
</script>

<template>
  <BaseCard as="article" interactive>
    <div class="card-heading">
      <span class="company">{{ job.companyName }}</span>

      <div class="actions">
        <BaseBadge v-if="hasMatchScore(job)" variant="green">
          매칭 {{ job.matchScore }}점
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
          <Bookmark
            :size="20"
            :fill="job.isScrapped ? 'currentColor' : 'none'"
            aria-hidden="true"
          />
        </Button>
      </div>
    </div>

    <h2 class="title">
      <RouterLink :to="{ name: 'job-detail', params: { id: job.id } }">
        {{ job.title }}
      </RouterLink>
    </h2>

    <div class="metadata">
      <span v-if="job.location" class="location">
        <MapPin :size="14" aria-hidden="true" />
        {{ job.location }}
      </span>

      <span>{{ careerLabel(job.careerType) }}</span>
      <span v-if="job.salaryText">{{ job.salaryText }}</span>
    </div>

    <div v-if="job.keywords?.length" class="skills">
      <BaseTag v-for="keyword in job.keywords" :key="keyword" :label="keyword" code />
    </div>

    <slot />

    <footer class="card-footer">
      <span class="deadline">{{ deadlineLabel(job) }}</span>

      <RouterLink class="detail-link" :to="{ name: 'job-detail', params: { id: job.id } }">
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
  color: var(--color-text-sub);
  font-size: 14px;
  overflow-wrap: anywhere;
}

.actions {
  flex-shrink: 0;
  gap: 8px;
}

.title {
  margin: 0;
  font-size: 18px;
  font-weight: 700;
  line-height: 26px;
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
  font-size: 13px;
}

.location {
  gap: 4px;
}

.skills {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}

.card-footer {
  justify-content: space-between;
  gap: 12px;
  padding-top: 12px;
  border-top: 1px solid var(--color-border);
  font-size: 13px;
}

.deadline {
  color: var(--color-text-sub);
}

.detail-link {
  gap: 4px;
  color: var(--color-primary-strong);
  font-weight: 600;
  text-decoration: none;
}

.detail-link:hover {
  text-decoration: underline;
}
</style>
