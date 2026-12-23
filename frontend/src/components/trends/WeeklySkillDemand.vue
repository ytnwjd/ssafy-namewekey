<script setup>
import { computed } from 'vue'
import { Line } from 'vue-chartjs'
import {
  Chart as ChartJS,
  CategoryScale,
  LinearScale,
  LineElement,
  PointElement,
  Tooltip,
} from 'chart.js'

import BaseCard from '@/components/common/BaseCard.vue'
import WidgetState from '@/components/main/WidgetState.vue'
import { fetchWeeklySkillDemand } from '@/api/trends'
import { useWidgetData } from '@/composables/useWidgetData'
import { formatCount, formatStamp } from '@/utils/skillComparison'
import { buildWeeklySkillChart, formatWeekLabel } from '@/utils/weeklySkillDemand'

ChartJS.register(CategoryScale, LinearScale, LineElement, PointElement, Tooltip)

const { data, isLoading, error, reload } = useWidgetData(fetchWeeklySkillDemand)

const chartData = computed(() => buildWeeklySkillChart(data.value))

const hasPoints = computed(() =>
  chartData.value.datasets.some((dataset) => dataset.data.some((value) => value !== null)),
)

const total = computed(() => (data.value?.weeks ?? []).reduce((sum, week) => sum + week.total, 0))

const syntheticCount = computed(() =>
  (data.value?.weeks ?? []).reduce((sum, week) => sum + week.syntheticCount, 0),
)

const chartOptions = {
  responsive: true,
  maintainAspectRatio: false,
  animation: false,
  interaction: {
    mode: 'index',
    intersect: false,
  },
  plugins: {
    legend: {
      display: false,
    },
    tooltip: {
      callbacks: {
        label: (context) => {
          const rate = context.parsed.y

          const week = data.value?.weeks?.[context.dataIndex]

          const skill = data.value?.series?.[context.datasetIndex]

          const point = skill?.points?.find((item) => item.weekStart === week?.startDate)

          if (rate == null || point?.count == null || week?.total == null) {
            return `${context.dataset.label}: 집계 없음`
          }

          return (
            `${context.dataset.label}: ${rate.toFixed(1)}% ` +
            `(${formatCount(point.count)}/${formatCount(week.total)}건)`
          )
        },
      },
    },
  },
  scales: {
    x: {
      grid: {
        display: false,
      },
      ticks: {
        autoSkip: false,
        maxRotation: 0,
      },
    },
    y: {
      beginAtZero: true,
      min: 0,
      max: 100,
      ticks: {
        stepSize: 20,
        callback: (value) => `${value}%`,
      },
      grid: {
        color: '#e9eadf',
      },
    },
  },
}

function getRate(skill, week) {
  const point = skill.points?.find((item) => item.weekStart === week.startDate)

  return point?.rate == null ? '—' : `${point.rate.toFixed(1)}%`
}
</script>

<template>
  <BaseCard as="section" title="스킬 수요 주간 추이" title-tag="h2" class="weekly-demand">
    <template #actions>
      <button class="refresh" type="button" :disabled="isLoading" @click="reload">
        ↻ 새로고침
      </button>
    </template>

    <p class="source-note">최근 8주 · 신규 등록 공고 대비 요구 비율</p>

    <WidgetState
      :is-loading="isLoading && !data"
      :error="error"
      :is-empty="!hasPoints"
      empty-text="최근 8주 동안 집계된 요구 기술이 없어요."
      @retry="reload"
    >
      <div class="series-legend" aria-label="기술별 그래프 색상">
        <span v-for="dataset in chartData.datasets" :key="dataset.label">
          <i :style="{ background: dataset.borderColor }" aria-hidden="true" />
          {{ dataset.label }}
        </span>
      </div>

      <div class="chart">
        <Line
          :data="chartData"
          :options="chartOptions"
          aria-label="주차별 신규 채용 공고 기술 요구 비율"
          role="img"
        />
      </div>

      <div class="source-note">
        <span>신규 공고 {{ formatCount(total) }}건</span>

        <span v-if="syntheticCount" class="synthetic">
          합성 공고 {{ formatCount(syntheticCount) }}건 포함 (실시장 통계 아님)
        </span>

        <span v-if="data.asOf"> 기준 {{ formatStamp(data.asOf) }} KST </span>

        <span>* 진행 중인 주차 · 빈 구간은 공고 없음</span>
      </div>

      <details class="detail-table">
        <summary>주차별 집계 상세</summary>

        <div class="table-scroll">
          <table>
            <thead>
              <tr>
                <th scope="col">주차</th>
                <th scope="col">신규 공고</th>

                <th v-for="skill in data.series" :key="skill.slug" scope="col">
                  {{ skill.name }}
                </th>
              </tr>
            </thead>

            <tbody>
              <tr v-for="week in data.weeks" :key="week.startDate">
                <th scope="row">{{ formatWeekLabel(week) }}</th>
                <td>{{ formatCount(week.total) }}건</td>

                <td v-for="skill in data.series" :key="skill.slug">
                  {{ getRate(skill, week) }}
                </td>
              </tr>
            </tbody>
          </table>
        </div>
      </details>
    </WidgetState>
  </BaseCard>
</template>

<style scoped>
.weekly-demand {
  min-width: 0;
  padding: 20px;
  gap: 8px;
}

.source-note {
  display: flex;
  flex-wrap: wrap;
  gap: 5px 12px;
  margin: 0;
  color: var(--color-text-sub);
  font-size: 11px;
  line-height: 1.5;
}

.synthetic {
  color: #955e25;
}

.refresh {
  padding: 6px 8px;
  border: 1px solid var(--color-border);
  border-radius: 7px;
  background: var(--color-card);
  color: var(--color-primary-strong);
  font: inherit;
  font-size: 12px;
  cursor: pointer;
}

.refresh:disabled {
  opacity: 0.6;
  cursor: default;
}

.series-legend {
  display: flex;
  gap: 8px 14px;
  flex-wrap: wrap;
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
  min-width: 0;
  height: 228px;
}

.detail-table {
  font-size: 11px;
  color: var(--color-text-sub);
}

summary {
  cursor: pointer;
}

.table-scroll {
  overflow-x: auto;
  margin-top: 8px;
}

table {
  width: 100%;
  min-width: 290px;
  border-collapse: collapse;
  font-size: 11px;
}

th,
td {
  padding: 7px;
  text-align: right;
  border-bottom: 1px solid var(--color-border);
  white-space: nowrap;
}

th:first-child {
  text-align: left;
}

@media (max-width: 420px) {
  .weekly-demand {
    padding: 14px;
  }

  .chart {
    height: 210px;
  }
}
</style>
