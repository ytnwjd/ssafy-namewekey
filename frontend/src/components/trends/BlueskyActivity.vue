<script setup>
import { computed, onMounted, onBeforeUnmount, ref, watch } from 'vue'
import { Line } from 'vue-chartjs'
import {
  Chart as ChartJS,
  CategoryScale,
  LinearScale,
  LineElement,
  PointElement,
  Tooltip,
} from 'chart.js'
import { fetchBlueskyMentions, fetchBlueskyRising } from '@/api/trends'
import { risingEmptyText } from '@/utils/skillComparison'
import WidgetState from '@/components/main/WidgetState.vue'
import { useWidgetData } from '@/composables/useWidgetData'
import { buildMentionSeries, rankMentionSkills, selectMentionSkills } from '@/utils/blueskyTrends'

ChartJS.register(CategoryScale, LinearScale, LineElement, PointElement, Tooltip)

const format = (value) => Number(value).toLocaleString('ko-KR')
const formatTime = (value, withDate = true) =>
  new Intl.DateTimeFormat('ko-KR', {
    timeZone: 'Asia/Seoul',
    ...(withDate ? { month: 'numeric', day: 'numeric' } : {}),
    hour: '2-digit',
    minute: '2-digit',
    hourCycle: 'h23',
  }).format(new Date(value))

const { data, isLoading, error, reload } = useWidgetData(fetchBlueskyRising, {
  immediate: false,
})
const rows = computed(() => data.value?.results ?? [])
const period = defineModel('period', { default: '24h' })
const expandedRanking = ref(false)
const visibleRows = computed(() => (expandedRanking.value ? rows.value : rows.value.slice(0, 6)))
const search = ref('')
const manualIds = ref(null)
const {
  data: mentions,
  isLoading: seriesLoading,
  error: seriesError,
  reload: reloadSeries,
} = useWidgetData(
  async (signal) => {
    const requestedPeriod = period.value
    const result = await fetchBlueskyMentions(requestedPeriod, signal)
    return { ...result, requestedPeriod }
  },
  { immediate: false },
)

const current = computed(() =>
  mentions.value?.requestedPeriod === period.value ? mentions.value : null,
)
const seriesEmptyText = computed(() =>
  current.value?.status === 'unavailable'
    ? 'Bluesky 집계 저장소가 아직 연결되지 않았어요.'
    : '선택한 기간의 언급량 집계가 아직 없어요.',
)

const skills = computed(() => rankMentionSkills(current.value, period.value))
const selectedIds = computed(() => selectMentionSkills(skills.value, manualIds.value))
const availableIds = computed(() => new Set(skills.value.map((skill) => skill.id)))
const filteredSkills = computed(() => {
  const term = search.value.trim().toLowerCase()
  return skills.value.filter((skill) => skill.name.toLowerCase().includes(term))
})
const canToggle = (id) =>
  availableIds.value.has(id) && (selectedIds.value.includes(id) || selectedIds.value.length < 5)

function toggle(id) {
  if (!canToggle(id)) return
  const ids = selectedIds.value
  manualIds.value = ids.includes(id) ? ids.filter((value) => value !== id) : [...ids, id]
}

function resetSelection() {
  manualIds.value = null
  search.value = ''
}
watch(period, () => {
  resetSelection()
  reloadSeries()
})

async function refresh() {
  await Promise.all([reload(), reloadSeries()])
}
let refreshTimer
onMounted(() => {
  refresh()
  refreshTimer = setInterval(() => {
    if (!document.hidden && !isLoading.value && !seriesLoading.value) refresh()
  }, 60_000)
})
onBeforeUnmount(() => clearInterval(refreshTimer))

const colors = ['#76834c', '#eb961e', '#a9bd70', '#547aa0', '#8e709e']
const series = computed(() =>
  selectedIds.value.map((id, index) => ({
    id,
    name: skills.value.find((skill) => skill.id === id)?.name ?? id,
    color: colors[index],
    points: buildMentionSeries(current.value, id, period.value),
  })),
)
const hasPoints = computed(() =>
  series.value.some((row) => row.points.some((point) => point.count !== null)),
)
const chartData = computed(() => ({
  labels: (series.value[0]?.points ?? []).map((point) =>
    formatTime(point.time, period.value !== '1h'),
  ),
  datasets: series.value.map((row) => ({
    label: row.name,
    data: row.points.map((point) => point.count),
    borderColor: row.color,
    backgroundColor: row.color,
    borderWidth: 2,
    pointRadius: 2,
    pointHoverRadius: 5,
    spanGaps: false,
  })),
}))
const chartOptions = {
  responsive: true,
  maintainAspectRatio: false,
  animation: false,
  interaction: { mode: 'index', intersect: false },
  plugins: {
    legend: { display: false },
    tooltip: {
      callbacks: { label: (context) => `${context.dataset.label}: ${format(context.raw)}건` },
    },
  },
  scales: {
    x: { grid: { display: false }, ticks: { autoSkip: true, maxTicksLimit: 6, maxRotation: 0 } },
    y: { beginAtZero: true, ticks: { precision: 0, maxTicksLimit: 5 }, grid: { color: '#e9eadf' } },
  },
}
</script>

<template>
  <section class="bluesky-card" aria-label="Bluesky 기술 트렌드">
    <div class="bluesky-grid">
      <div class="ranking">
        <div class="ranking-heading">
          <h2 class="section-title">실시간 급상승 키워드</h2>
          <span v-if="data?.status === 'available' && rows.length" class="live">LIVE</span>
        </div>
        <p class="source-note">Bluesky · 최근 1시간 / 직전 1시간 비교</p>
        <WidgetState
          :is-loading="isLoading && !data"
          :error="error"
          :is-empty="!rows.length"
          :empty-text="risingEmptyText(data)"
          @retry="reload"
        >
          <ol class="keyword-list">
            <li v-for="row in visibleRows" :key="row.skillId">
              <button
                type="button"
                class="keyword"
                :class="{ active: selectedIds.includes(String(row.skillId)) }"
                :aria-pressed="selectedIds.includes(String(row.skillId))"
                :disabled="!canToggle(String(row.skillId))"
                @click="toggle(String(row.skillId))"
              >
                <span class="keyword-label">
                  <span class="rank">{{ row.rank }}</span>
                  <strong class="keyword-name">{{ row.name }}</strong>
                </span>
                <span class="amount" :title="`직전 ${format(row.previousCount)}건`">{{
                  format(row.mentionCount)
                }}</span>
                <span class="growth" :title="`증가 ${format(row.changeCount)}건`">{{
                  row.isNew ? 'NEW' : `▲ ${row.growthRate}%`
                }}</span>
              </button>
            </li>
          </ol>
          <button
            v-if="rows.length > 6"
            class="refresh"
            type="button"
            :aria-expanded="expandedRanking"
            @click="expandedRanking = !expandedRanking"
          >
            {{ expandedRanking ? '상위 6개만 보기' : `전체 ${rows.length}개 보기` }}
          </button>
        </WidgetState>
        <p class="source-note ranking-note">
          <span v-if="data?.latestBucket"
            >마지막 집계 {{ formatTime(data.latestBucket) }} KST ·
          </span>
          <span v-if="data?.status === 'stale'">최근 집계 지연 · </span>
          증가 건수 기준
        </p>
      </div>
      <div class="detail">
        <div class="detail-header">
          <div>
            <h2 class="section-title">키워드 언급량 추이</h2>
            <p class="detail-label">
              {{ manualIds === null ? '언급량 TOP 5' : '선택 기술 비교' }}
            </p>
          </div>
          <button
            type="button"
            class="refresh"
            :disabled="isLoading || seriesLoading"
            @click="refresh"
          >
            ↻ 새로고침
          </button>
        </div>

        <WidgetState
          :is-loading="seriesLoading"
          :error="seriesError"
          :is-empty="!skills.length"
          :empty-text="seriesEmptyText"
          @retry="reloadSeries"
        >
          <div v-if="hasPoints">
            <div class="series-legend" aria-label="비교 기술과 그래프 색상">
              <span v-for="row in series" :key="row.id">
                <i :style="{ background: row.color }" aria-hidden="true"></i>
                {{ row.name }}
              </span>
            </div>
            <div class="chart">
              <Line
                :data="chartData"
                :options="chartOptions"
                aria-label="선택 기술 언급량 비교"
                role="img"
              />
            </div>
          </div>
          <p v-else class="chart-note">비교할 기술을 한 개 이상 선택해 주세요.</p>
          <details class="compare-settings">
            <summary>비교 기술 선택 · {{ selectedIds.length }}/5개</summary>
            <div class="compare-controls">
              <div class="compare-toolbar">
                <input v-model="search" aria-label="기술명 검색" placeholder="기술명 검색" />
                <button type="button" class="refresh" @click="resetSelection">TOP 5 초기화</button>
              </div>
              <p class="selection-count">비교 기술 {{ selectedIds.length }}/5개</p>
              <div class="skill-options" role="group" aria-label="비교 기술 선택">
                <label
                  v-for="skill in filteredSkills"
                  :key="skill.id"
                  :class="{ chosen: selectedIds.includes(skill.id) }"
                >
                  <input
                    type="checkbox"
                    :checked="selectedIds.includes(skill.id)"
                    :disabled="!canToggle(skill.id)"
                    @change="toggle(skill.id)"
                  />
                  {{ skill.name }} · {{ format(skill.total) }}건
                </label>
                <p v-if="!filteredSkills.length" class="chart-note">검색 결과가 없어요.</p>
              </div>
            </div>
          </details>
          <p class="chart-note">
            집계 기준 {{ formatTime(current.asOf) }} KST · 빈 구간은 집계 기록 없음이며 0건으로
            간주하지 않아요.
          </p>
        </WidgetState>
      </div>
    </div>
  </section>
</template>

<style scoped>
.bluesky-card {
  min-width: 0;
}
.bluesky-grid {
  display: grid;
  grid-template-columns: minmax(0, 36fr) minmax(0, 64fr);
  gap: 16px;
  align-items: stretch;
}
.ranking,
.detail {
  display: flex;
  flex-direction: column;
  gap: 8px;
  min-width: 0;
  min-height: 340px;
  padding: 20px;
  border: 1px solid var(--color-border);
  border-radius: var(--radius-card);
  background: var(--color-card);
}
.ranking-heading,
.detail-header {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
  justify-content: space-between;
}
.ranking-heading {
  justify-content: flex-start;
}
.section-title {
  margin: 0;
  font-size: 17px;
  font-weight: 700;
  letter-spacing: -0.025em;
}
.live {
  background: #f4a51e;
  color: #302416;
  font-size: 10px;
  border-radius: 10px;
  padding: 2px 7px;
  font-weight: 700;
}
.keyword-list {
  list-style: none;
  padding: 0;
  margin: 6px 0;
}
.keyword {
  display: grid;
  grid-template-columns: minmax(0, 1fr) 55px 66px;
  gap: 8px;
  width: 100%;
  align-items: center;
  border: 0;
  border-bottom: 1px solid var(--color-border);
  padding: 11px 0;
  background: transparent;
  color: var(--color-text);
  font: inherit;
  text-align: right;
  cursor: pointer;
}
.keyword:not(:disabled):hover,
.keyword.active {
  background: #f6f7ef;
}
.keyword:disabled {
  cursor: default;
}
.keyword-label {
  display: flex;
  gap: 10px;
  align-items: center;
  min-width: 0;
  text-align: left;
}
.keyword-name {
  font-size: 13px;
  font-weight: 500;
  overflow-wrap: anywhere;
}
.rank {
  color: var(--color-primary-strong);
  width: 15px;
  flex: none;
  font-size: 12px;
  font-weight: 700;
}
.amount,
.growth {
  font-size: 12px;
  white-space: nowrap;
  font-variant-numeric: tabular-nums;
}
.amount {
  color: var(--color-text-sub);
}
.growth {
  color: #657b43;
  font-weight: 600;
}
.detail-label,
.chart-note,
.source-note {
  color: var(--color-text-sub);
  font-size: 11px;
  margin: 0;
  line-height: 1.5;
}
.ranking-note {
  margin-top: auto;
}
.refresh {
  color: var(--color-primary-strong);
  border: 1px solid var(--color-border);
  border-radius: 6px;
  background: var(--color-card);
  padding: 5px 8px;
  font: inherit;
  font-size: 11px;
  cursor: pointer;
}
.refresh:disabled {
  opacity: 0.6;
  cursor: default;
}
.keyword:focus-visible,
.refresh:focus-visible,
summary:focus-visible {
  outline: 2px solid var(--color-primary);
  outline-offset: 2px;
}
.series-legend {
  display: flex;
  gap: 6px 12px;
  flex-wrap: wrap;
  margin: 8px 0 10px;
  font-size: 12px;
}
.series-legend span {
  display: inline-flex;
  align-items: center;
  gap: 5px;
}
.series-legend i {
  width: 12px;
  height: 3px;
  border-radius: 2px;
}
.chart {
  position: relative;
  height: 244px;
}
.compare-settings {
  font-size: 12px;
  margin: 8px 0;
  color: var(--color-text-sub);
}
.compare-settings summary {
  cursor: pointer;
}
.compare-controls {
  display: grid;
  gap: 8px;
  margin: 10px 0;
}
.compare-toolbar {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}
.compare-toolbar input {
  flex: 1;
  min-width: 100px;
  border: 1px solid var(--color-border);
  border-radius: 6px;
  padding: 6px;
  background: var(--color-card);
  color: var(--color-text);
  font: inherit;
}
.selection-count {
  margin: 0;
  font-size: 11px;
}
.skill-options {
  display: flex;
  flex-wrap: wrap;
  gap: 5px;
  max-height: 110px;
  overflow-y: auto;
}
.skill-options label {
  display: flex;
  align-items: center;
  gap: 4px;
  padding: 4px 6px;
  border: 1px solid var(--color-border);
  border-radius: 6px;
  color: var(--color-text);
  font-size: 11px;
  cursor: pointer;
}
.skill-options label.chosen {
  border-color: #a6b289;
  background: #f0f3e7;
}
.skill-options input {
  accent-color: #637c3d;
  margin: 0;
}
.skill-options label:has(input:disabled) {
  color: var(--color-text-sub);
  cursor: default;
}
@media (max-width: 850px) {
  .bluesky-grid {
    grid-template-columns: minmax(0, 1fr);
  }
  .ranking,
  .detail {
    min-height: 0;
  }
}
@media (max-width: 420px) {
  .ranking,
  .detail {
    padding: 14px;
  }
  .keyword {
    grid-template-columns: minmax(0, 1fr) 49px 57px;
    gap: 5px;
  }
  .chart {
    height: 220px;
  }
}
</style>
