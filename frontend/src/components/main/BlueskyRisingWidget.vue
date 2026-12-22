<script setup>
import { computed, onBeforeUnmount, onMounted } from 'vue'
import { RouterLink } from 'vue-router'
import { fetchBlueskyRising } from '@/api/trends'
import BaseCard from '@/components/common/BaseCard.vue'
import WidgetState from '@/components/main/WidgetState.vue'
import { useWidgetData } from '@/composables/useWidgetData'
import { formatCount, formatStamp, risingEmptyText } from '@/utils/skillComparison'

const { data, isLoading, error, reload } = useWidgetData(fetchBlueskyRising)
const rows = computed(() => (data.value?.results ?? []).slice(0, 5))
let timer
onMounted(() => {
  timer = setInterval(() => {
    if (!document.hidden && !isLoading.value) reload()
  }, 60_000)
})
onBeforeUnmount(() => clearInterval(timer))
</script>

<template>
  <BaseCard as="section" title="Bluesky 급상승 기술" title-tag="h2">
    <template #actions>
      <RouterLink class="more" to="/trends">전체 보기 ›</RouterLink>
    </template>
    <p class="caption">
      최근 1시간 · 직전 1시간 대비
      <span v-if="data?.latestBucket"> · 마지막 집계 {{ formatStamp(data.latestBucket) }} KST</span>
    </p>
    <p v-if="data?.status === 'stale' && rows.length" class="notice">
      최근 집계가 지연되고 있어요.
    </p>
    <WidgetState
      :is-loading="isLoading && !data"
      :error="error"
      :is-empty="!rows.length"
      :empty-text="risingEmptyText(data)"
      @retry="reload"
    >
      <ol class="list">
        <li v-for="(row, index) in rows" :key="row.skillId">
          <span class="rank" :class="{ first: index === 0 }">{{ index + 1 }}</span>
          <span class="name">{{ row.name }}</span>
          <span class="count">
            <strong>{{ formatCount(row.mentionCount) }}건</strong>
            <small>+{{ formatCount(row.changeCount) }}건</small>
          </span>
          <span class="growth">{{ row.isNew ? 'NEW' : `+${row.growthRate}%` }}</span>
        </li>
      </ol>
    </WidgetState>
  </BaseCard>
</template>

<style scoped>
.more {
  color: var(--color-text-sub);
  text-decoration: none;
  font-size: 12px;
}
.more:hover {
  text-decoration: underline;
}
.caption,
.notice {
  margin: 0;
  color: var(--color-text-sub);
  font-size: 12px;
  line-height: 1.5;
}
.notice {
  color: #95612c;
}
.list {
  margin: 0;
  padding: 0;
  list-style: none;
}
.list li {
  display: grid;
  grid-template-columns: 25px minmax(0, 1fr) auto auto;
  gap: 9px;
  align-items: center;
  padding: 11px 0;
  border-bottom: 1px solid var(--color-border);
}
.list li:last-child {
  border-bottom: 0;
}
.rank {
  display: grid;
  place-items: center;
  height: 25px;
  border-radius: 7px;
  background: #f0f1eb;
  font-size: 12px;
  font-weight: 700;
  color: #666d55;
}
.rank.first {
  background: #e7e9c3;
  color: #4b5831;
}
.name {
  font-size: 13px;
  font-weight: 650;
  overflow-wrap: anywhere;
}
.count {
  display: grid;
  justify-items: end;
  font-size: 12px;
}
.count small {
  color: var(--color-text-sub);
}
.growth {
  background: #e9f2e9;
  color: #3d7048;
  padding: 4px 6px;
  font-size: 11px;
  font-weight: 700;
  border-radius: 5px;
  white-space: nowrap;
}
</style>
