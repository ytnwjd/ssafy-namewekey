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
import {
  buildMentionSeries,
  rankMentionSkills,
  selectMentionSkills,
  PERIODS,
} from '@/utils/blueskyTrends'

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
const period = ref('24h')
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

const colors = ['#637c3d', '#406faa', '#b57432', '#8056a0', '#16847d']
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
    pointRadius: period.value === '7d' ? 1.5 : 2.5,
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
const maximum = computed(() =>
  Math.max(1, ...rows.value.flatMap((row) => [row.mentionCount, row.previousCount])),
)
const width = (value) => `${(value / maximum.value) * 100}%`
</script>

<template>
  <section class="bluesky-card" aria-label="Bluesky 기술 트렌드">
    <div class="source-line">
      <span><span class="source-dot"></span> Bluesky 게시글 · 최근 1시간 / 직전 1시간 비교</span>
      <span v-if="data?.asOf">집계 기준 {{ formatTime(data.asOf) }} KST · 5분 지연</span>
      <span v-if="data?.latestBucket">마지막 집계 {{ formatTime(data.latestBucket) }} KST</span>
      <span v-if="data?.status === 'stale'">최근 집계 지연</span>
      <button type="button" class="refresh" :disabled="isLoading || seriesLoading" @click="refresh">
        ↻ 새로고침
      </button>
    </div>

    <div class="bluesky-grid" :class="{ 'empty-ranking': !isLoading && !rows.length }">
      <div class="ranking">
        <h2 class="section-title">실시간 급상승 키워드 TOP 10</h2>
        <WidgetState
          :is-loading="isLoading && !data"
          :error="error"
          :is-empty="!rows.length"
          :empty-text="risingEmptyText(data)"
          @retry="reload"
        >
          <div class="list-head"><span>기술 키워드</span><span>언급량</span><span>증감</span></div>
          <ol class="keyword-list">
            <li v-for="row in rows" :key="row.skillId">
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
                  <span class="keyword-body">
                    <strong>{{ row.name }}</strong>
                    <span class="bars" aria-hidden="true">
                      <span class="track"><i :style="{ width: width(row.mentionCount) }"></i></span>
                      <span class="track previous"
                        ><i :style="{ width: width(row.previousCount) }"></i
                      ></span>
                    </span>
                  </span>
                </span>
                <span class="amount">
                  <strong>{{ format(row.mentionCount) }}</strong>
                  <small>직전 {{ format(row.previousCount) }}</small>
                </span>
                <span class="growth">
                  <strong>{{ row.isNew ? 'NEW' : `+${row.growthRate}%` }}</strong>
                  <small>+{{ format(row.changeCount) }}건</small>
                </span>
              </button>
            </li>
          </ol>
          <p class="key">
            <span><i></i> 최근 1시간</span><span><i></i> 직전 1시간</span>
          </p>
        </WidgetState>
      </div>
      <div class="detail">
        <div class="detail-header">
          <div>
            <h2 class="section-title">키워드 언급량 추이</h2>
            <p class="detail-label">
              {{ manualIds === null ? '언급량 TOP 5' : '선택 기술 비교' }}
            </p>
          </div>
          <div class="period-buttons" role="group" aria-label="조회 기간">
            <button
              v-for="item in PERIODS"
              :key="item.value"
              type="button"
              :aria-pressed="period === item.value"
              :class="{ active: period === item.value }"
              @click="period = item.value"
            >
              {{ item.label }}
            </button>
          </div>
        </div>

        <WidgetState
          :is-loading="seriesLoading"
          :error="seriesError"
          :is-empty="!skills.length"
          :empty-text="seriesEmptyText"
          @retry="reloadSeries"
        >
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
          <p class="chart-note">
            집계 기준 {{ formatTime(current.asOf) }} KST · 빈 구간은 집계 기록 없음이며 0건으로
            간주하지 않아요.
          </p>
        </WidgetState>
      </div>
    </div>
    <p class="source-note">
      급상승 순위는 최근 1시간의 증가 건수 기준, 그래프는 선택 기간의 실제 집계 언급량 기준이에요.
    </p>
  </section>
</template>

<style scoped>
.bluesky-card {
  display: flex;
  flex-direction: column;
  min-width: 0;
  gap: 12px;
}
.source-line {
  display: flex;
  flex-wrap: wrap;
  justify-content: space-between;
  gap: 6px 14px;
  color: var(--color-text-sub);
  font-size: 12px;
  line-height: 1.5;
}
.source-dot {
  display: inline-block;
  width: 7px;
  height: 7px;
  border-radius: 50%;
  background: #587caa;
  margin-right: 5px;
}
.bluesky-grid {
  display: grid;
  grid-template-columns: minmax(0, 1fr) minmax(0, 1.35fr);
  gap: 16px;
  align-items: start;
}
.bluesky-grid.empty-ranking {
  grid-template-columns: minmax(0, 1fr);
}

.ranking,
.detail {
  min-width: 0;
  padding: 20px;
  border: 1px solid var(--color-border);
  border-radius: var(--radius-card);
  background: var(--color-card);
}
.list-head,
.keyword {
  display: grid;
  grid-template-columns: minmax(0, 1fr) 75px 66px;
  gap: 8px;
  align-items: center;
  text-align: right;
}
.list-head {
  padding: 6px 10px;
  color: var(--color-text-sub);
  font-size: 11px;
}
.list-head span:first-child {
  text-align: left;
}
.keyword-list {
  list-style: none;
  margin: 0;
  padding: 0;
  display: grid;
  gap: 3px;
}
.keyword {
  width: 100%;
  background: transparent;
  border: 1px solid transparent;
  border-radius: 9px;
  color: var(--color-text);
  font: inherit;
  padding: 8px 9px;
  cursor: pointer;
}
.keyword:not(:disabled):hover,
.keyword.active {
  background: #f2f4ea;
  border-color: #dce1cc;
}
.keyword:disabled {
  cursor: default;
}
.section-title {
  font-size: 18px;
  font-weight: 700;
  line-height: 1.4;
  letter-spacing: -0.025em;
  margin: 0 0 8px;
}
.keyword-label {
  display: flex;
  align-items: center;
  gap: 8px;
  min-width: 0;
  text-align: left;
}
.rank {
  text-align: center;
  font-size: 12px;
  color: var(--color-text-sub);
  width: 19px;
  flex: none;
  font-weight: 600;
}
.keyword-body {
  display: grid;
  gap: 5px;
  flex: 1;
  min-width: 0;
}
.keyword-body strong {
  font-size: 13px;
  overflow-wrap: anywhere;
}
.bars {
  display: grid;
  gap: 3px;
}
.track {
  background: #e8eadf;
  border-radius: 6px;
  height: 5px;
  overflow: hidden;
  display: block;
}
.track i {
  display: block;
  height: 100%;
  background: #76894d;
  border-radius: 6px;
}
.track.previous i {
  background: #b4b9a4;
}
.amount,
.growth {
  display: grid;
  gap: 3px;
  font-variant-numeric: tabular-nums;
  white-space: nowrap;
}
.amount strong,
.growth strong {
  font-size: 12px;
}
.amount small,
.growth small {
  font-size: 10px;
  color: var(--color-text-sub);
}
.growth strong {
  color: #39734f;
}
.key {
  display: flex;
  gap: 12px;
  flex-wrap: wrap;
  margin: 9px 0 0 10px;
  color: var(--color-text-sub);
  font-size: 11px;
}
.key i {
  display: inline-block;
  width: 8px;
  height: 8px;
  border-radius: 2px;
  background: #76894d;
  margin-right: 3px;
}
.key span + span i {
  background: #b4b9a4;
}
.detail {
  min-height: 285px;
}
.detail-header {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 12px;
}
.detail-label {
  font-size: 12px;
  color: var(--color-text-sub);
  margin: 0 0 3px;
}
.detail h2 {
  overflow-wrap: anywhere;
}
.period-buttons {
  display: flex;
  gap: 3px;
  background: #e9ebdf;
  padding: 3px;
  border-radius: 8px;
}
.period-buttons button,
.refresh {
  border: 1px solid transparent;
  font: inherit;
  font-size: 12px;
  color: var(--color-text-sub);
  background: transparent;
  padding: 6px 9px;
  border-radius: 6px;
  cursor: pointer;
  white-space: nowrap;
}
.period-buttons button.active {
  background: white;
  color: var(--color-primary-strong);
  font-weight: 600;
  border-color: #e0e3d8;
}
.refresh {
  color: var(--color-primary-strong);
  border: 1px solid var(--color-border);
  background: var(--color-card);
}
.refresh:disabled {
  opacity: 0.6;
  cursor: default;
}
.keyword:focus-visible,
.period-buttons button:focus-visible,
.refresh:focus-visible {
  outline: 2px solid var(--color-primary);
  outline-offset: 2px;
}
.compare-controls {
  display: grid;
  gap: 8px;
  margin: 16px 0;
}
.compare-toolbar {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}
.compare-toolbar input {
  flex: 1;
  min-width: 100px;
  padding: 8px 10px;
  border: 1px solid var(--color-border);
  border-radius: 6px;
  font: inherit;
  font-size: 12px;
  background: var(--color-card);
  color: var(--color-text);
}
.selection-count {
  margin: 0;
  color: var(--color-text-sub);
  font-size: 12px;
}
.skill-options {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  max-height: 110px;
  overflow-y: auto;
}
.skill-options label {
  display: flex;
  align-items: center;
  gap: 4px;
  padding: 5px 7px;
  border: 1px solid var(--color-border);
  border-radius: 6px;
  background: var(--color-card);
  font-size: 12px;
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
.series-legend {
  display: flex;
  flex-wrap: wrap;
  gap: 6px 14px;
  margin: 0 0 10px;
  font-size: 12px;
}
.series-legend span {
  display: inline-flex;
  align-items: center;
  gap: 5px;
}
.series-legend i {
  width: 12px;
  height: 4px;
  border-radius: 2px;
}
.chart {
  position: relative;
  height: 256px;
}
.chart-note,
.source-note {
  margin: 0;
  font-size: 11px;
  color: var(--color-text-sub);
  line-height: 1.5;
}
.chart-note {
  margin-top: 10px;
}
@media (max-width: 960px) {
  .bluesky-grid {
    grid-template-columns: minmax(0, 1fr);
    gap: 16px;
  }
}
@media (max-width: 420px) {
  .list-head,
  .keyword {
    grid-template-columns: minmax(0, 1fr) 58px 60px;
    gap: 5px;
  }
  .ranking,
  .detail {
    padding: 12px;
  }
}
</style>
