<script setup>
import { computed, ref } from 'vue'
import BaseCard from '@/components/common/BaseCard.vue'
import WidgetState from '@/components/main/WidgetState.vue'
import { fetchRoleSkillDemand } from '@/api/trends'
import { useWidgetData } from '@/composables/useWidgetData'
import { formatCount, formatStamp } from '@/utils/skillComparison'
import { roleSkillRate, formatRoleSkillRate } from '@/utils/roleSkillDemand'

const { data, isLoading, error, reload } = useWidgetData(fetchRoleSkillDemand)
const selectedSlug = ref('backend')
const roles = computed(() => data.value?.results ?? [])
const role = computed(
  () => roles.value.find((item) => item.slug === selectedSlug.value) ?? roles.value[0],
)

function barWidth(count, total) {
  const rate = roleSkillRate(count, total)
  return `${Math.min(100, Math.max(0, rate ?? 0))}%`
}
</script>

<template>
  <BaseCard as="section" title="직무별 요구 기술 TOP 5" title-tag="h2" class="role-demand">
    <template #actions>
      <select
        v-if="roles.length"
        :value="role?.slug"
        aria-label="직무 선택"
        @change="selectedSlug = $event.target.value"
      >
        <option v-for="item in roles" :key="item.slug" :value="item.slug">{{ item.name }}</option>
      </select>
      <button type="button" class="refresh" :disabled="isLoading" @click="reload">
        ↻ 새로고침
      </button>
    </template>

    <WidgetState
      :is-loading="isLoading && !data"
      :error="error"
      :is-empty="!role"
      empty-text="직무별 기술 수요 데이터를 준비하고 있어요."
      @retry="reload"
    >
      <div v-if="role">
        <ol v-if="role.skills.length" class="rank-list">
          <li v-for="(skill, index) in role.skills" :key="skill.slug" class="rank-row">
            <span class="rank">{{ index + 1 }}</span>
            <strong class="skill-name" :title="`${formatCount(skill.count)}건`">{{
              skill.name
            }}</strong>
            <div
              class="track"
              role="img"
              :aria-label="`${formatCount(skill.count)}건 / ${formatCount(role.total)}건`"
            >
              <span :style="{ width: barWidth(skill.count, role.total) }" />
            </div>
            <strong class="rate">{{ formatRoleSkillRate(skill.count, role.total) }}</strong>
          </li>
        </ol>
        <p v-else class="empty-role">
          {{ role.total ? '요구 기술이 집계되지 않았어요.' : '현재 모집 중인 공고가 없어요.' }}
        </p>
        <footer class="source-note">
          <span>모집 중 {{ formatCount(role.total) }}건 · 필수/우대 포함</span>
          <span v-if="role.syntheticCount" class="synthetic"
            >합성 공고 {{ formatCount(role.syntheticCount) }}건 포함 (실시장 통계 아님)</span
          >
          <span v-if="data.asOf">집계 기준 {{ formatStamp(data.asOf) }} KST</span>
        </footer>
      </div>
    </WidgetState>
  </BaseCard>
</template>

<style scoped>
.role-demand {
  min-width: 0;
  padding: 20px;
}
.role-demand :deep(.head) {
  flex-wrap: wrap;
}
select,
.refresh {
  border: 1px solid var(--color-border);
  border-radius: 7px;
  background: var(--color-card);
  color: var(--color-text);
  font: inherit;
  font-size: 12px;
  padding: 6px 8px;
}
.refresh {
  cursor: pointer;
  color: var(--color-primary-strong);
}
.refresh:disabled {
  opacity: 0.6;
  cursor: default;
}
.rank-list {
  display: grid;
  gap: 16px;
  list-style: none;
  margin: 8px 0 18px;
  padding: 0;
}
.rank-row {
  display: grid;
  grid-template-columns: 16px minmax(65px, 1.1fr) minmax(0, 3fr) 54px;
  gap: 9px;
  align-items: center;
}
.rank {
  font-size: 12px;
  color: var(--color-primary-strong);
  font-weight: 700;
}
.skill-name {
  font-size: 13px;
  font-weight: 500;
  overflow-wrap: anywhere;
}
.rate {
  font-size: 12px;
  text-align: right;
  font-variant-numeric: tabular-nums;
}
.track {
  height: 9px;
  border-radius: 8px;
  background: #f2f2e8;
  overflow: hidden;
}
.track span {
  display: block;
  height: 100%;
  border-radius: inherit;
  background: #76834c;
}
.source-note {
  display: flex;
  flex-wrap: wrap;
  gap: 5px 12px;
  font-size: 11px;
  color: var(--color-text-sub);
  line-height: 1.5;
}
.synthetic {
  color: #955e25;
}
.empty-role {
  margin: 0;
  min-height: 120px;
  display: grid;
  place-items: center;
  color: var(--color-text-sub);
  font-size: 12px;
  text-align: center;
}
@media (max-width: 420px) {
  .role-demand {
    padding: 14px;
  }
  .rank-row {
    grid-template-columns: 14px minmax(64px, 1fr) minmax(0, 2fr) 48px;
    gap: 6px;
  }
}
</style>
