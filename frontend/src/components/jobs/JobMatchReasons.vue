<script setup>
import BaseBadge from '@/components/common/BaseBadge.vue'
import { formatDateTime } from '@/utils/date'
import { missingJobSkillLabels } from '@/utils/jobs'

defineProps({
  job: {
    type: Object,
    required: true,
  },
})
</script>

<template>
  <section class="match-reasons">
    <h3>추천 이유</h3>

    <div v-if="job.isRoleMatched !== null && job.isRoleMatched !== undefined">
      <BaseBadge :variant="job.isRoleMatched ? 'green' : 'neutral'">
        {{ job.isRoleMatched ? '희망 직군 일치' : '희망 직군 불일치' }}
      </BaseBadge>
    </div>

    <div class="skill-group">
      <span class="label">보유 기술</span>

      <div class="badges">
        <BaseBadge v-for="skill in job.matchedSkillSlugs" :key="skill" variant="owned">
          {{ skill }}
        </BaseBadge>

        <span v-if="!job.matchedSkillSlugs?.length" class="empty"> 일치하는 기술이 없어요. </span>
      </div>
    </div>

    <div class="skill-group">
      <span class="label">부족한 기술</span>

      <div class="badges">
        <BaseBadge v-for="skill in missingJobSkillLabels(job)" :key="skill" variant="missing">
          {{ skill }}
        </BaseBadge>

        <span v-if="!job.missingSkillSlugs?.length" class="empty">
          {{ job.missingSkillSlugs == null ? '매칭 정보 없음' : '부족한 기술이 없어요.' }}
        </span>
      </div>
    </div>

    <p v-if="job.computedAt" class="computed-at">매칭 기준: {{ formatDateTime(job.computedAt) }}</p>
  </section>
</template>

<style scoped>
.match-reasons {
  display: flex;
  flex-direction: column;
  gap: 12px;
  padding: 12px;
  border: 1px solid var(--color-border);
  border-radius: var(--radius-control);
  background: var(--color-bg);
}

h3 {
  margin: 0;
  font-size: 14px;
  font-weight: 600;
}

.skill-group {
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.label {
  font-size: 12px;
  font-weight: 600;
}

.badges {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}

.empty,
.computed-at {
  margin: 0;
  color: var(--color-text-sub);
  font-size: 12px;
}
</style>
