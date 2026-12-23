<script setup>
import { ref } from 'vue'
import GithubActivity from '@/components/trends/GithubActivity.vue'
import BlueskyActivity from '@/components/trends/BlueskyActivity.vue'
import SkillComparison from '@/components/trends/SkillComparison.vue'
import RoleSkillRankings from '@/components/trends/RoleSkillRankings.vue'
import WeeklySkillDemand from '@/components/trends/WeeklySkillDemand.vue'
import { PERIODS } from '@/utils/blueskyTrends'

const period = ref('24h')
</script>

<template>
  <GithubActivity>
    <template #header-actions>
      <div class="period-switch" role="group" aria-label="Bluesky 조회 기간">
        <button
          v-for="item in PERIODS"
          :key="item.value"
          type="button"
          :aria-pressed="period === item.value"
          @click="period = item.value"
        >
          {{ item.label }}
        </button>
      </div>
    </template>
    <template #bluesky>
      <BlueskyActivity v-model:period="period" />
    </template>
    <template #comparison>
      <div class="market-panels">
        <WeeklySkillDemand />
        <RoleSkillRankings />
      </div>
      <SkillComparison />
    </template>
  </GithubActivity>
</template>

<style scoped>
.period-switch {
  display: flex;
  flex: none;
  padding: 4px;
  border-radius: 9px;
  background: #f2f2e8;
  gap: 2px;
}
.period-switch button {
  border: 0;
  border-radius: 7px;
  background: transparent;
  color: var(--color-text-sub);
  cursor: pointer;
  font: inherit;
  font-size: 12px;
  padding: 7px 12px;
  white-space: nowrap;
}
.period-switch button[aria-pressed='true'] {
  color: var(--color-primary-strong);
  background: var(--color-card);
  font-weight: 700;
  box-shadow: 0 1px 3px #2020150c;
}
.period-switch button:focus-visible {
  outline: 2px solid var(--color-primary);
  outline-offset: 2px;
}

.market-panels {
  display: grid;
  grid-template-columns: minmax(0, 60fr) minmax(0, 40fr);
  gap: 16px;
  align-items: stretch;
  min-width: 0;
}

@media (max-width: 850px) {
  .market-panels {
    grid-template-columns: minmax(0, 1fr);
  }
}
</style>
