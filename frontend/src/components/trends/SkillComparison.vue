<script setup>
import { computed, ref } from 'vue'
import { fetchSkillComparison } from '@/api/trends'
import BaseCard from '@/components/common/BaseCard.vue'
import WidgetState from '@/components/main/WidgetState.vue'
import { useWidgetData } from '@/composables/useWidgetData'
import { comparisonRows, formatCount, formatRate, formatStamp } from '@/utils/skillComparison'

const { data, isLoading, error, reload } = useWidgetData(fetchSkillComparison)
const search = ref('')
const order = ref('market')
const expanded = ref(false)
const rows = computed(() =>
  comparisonRows(data.value, { search: search.value, order: order.value }),
)
const visible = computed(() => (expanded.value ? rows.value : rows.value.slice(0, 5)))
const metric = (value) => formatRate(value)
const gapText = (n) => {
  if (n == null) return '비교 불가'
  if (n > 0) return `요구 높음 +${n.toFixed(1)}%p`
  if (n < 0) return `보유 높음 ${Math.abs(n).toFixed(1)}%p`
  return '요구·보유 동일'
}
const statusText = (source) => {
  if (source?.status === 'unavailable') return '데이터 미연결'
  if (source?.status === 'stale') return '집계 지연'
  if (!source?.total) return '집계 없음'
  return '집계 확인'
}
</script>

<template>
  <BaseCard as="section" title="시장 × 개발자 × 우리 반 비교" title-tag="h2" class="comparison">
    <template #actions>
      <button class="quiet-button" type="button" :disabled="isLoading" @click="reload">
        ↻ 새로고침
      </button>
    </template>
    <WidgetState
      :is-loading="isLoading && !data"
      :error="error"
      :is-empty="!data"
      empty-text="기술 비교 데이터를 준비하고 있어요."
      @retry="reload"
    >
      <div class="sources">
        <span>모집 중 {{ formatCount(data.market.total) }}건</span>
        <span v-if="data.market.syntheticCount" class="demo">
          합성 공고 {{ formatCount(data.market.syntheticCount) }}건 포함 (실시장 통계 아님)
        </span>
        <span
          >Bluesky {{ formatCount(data.bluesky.total) }}건 · {{ statusText(data.bluesky) }}</span
        >
        <span>GitHub {{ formatCount(data.github.total) }}건 · {{ statusText(data.github) }}</span>
        <span>우리 반 {{ formatCount(data.classroom.total) }}명</span>
      </div>

      <div class="controls">
        <label class="search">
          <span class="sr-only">기술 검색</span>
          <input
            v-model="search"
            type="search"
            placeholder="기술 이름 검색"
            @input="expanded = false"
          />
        </label>
        <label class="sort">
          <span>정렬</span>
          <select v-model="order" @change="expanded = false">
            <option value="market">공고 요구 비율</option>
            <option value="bluesky">Bluesky 언급 비중</option>
            <option value="github">GitHub 활동 비중</option>
            <option value="classroom">우리 반 보유 비율</option>
            <option value="gap">요구-보유 차이</option>
          </select>
        </label>
      </div>
      <p v-if="!rows.length" class="intro" aria-live="polite">해당하는 관측 기술이 없어요.</p>
      <div v-else class="table-scroll" tabindex="0" aria-label="기술 비교 표">
        <table>
          <thead>
            <tr>
              <th scope="col">기술</th>
              <th scope="col">공고 요구</th>
              <th scope="col">개발자 언급<br /><small>Bluesky 비중</small></th>
              <th scope="col">GitHub 활동<br /><small>이벤트 비중</small></th>
              <th scope="col">우리 반 보유</th>
              <th scope="col">인사이트<br /><small>요구·보유 차이</small></th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="row in visible" :key="row.slug">
              <th scope="row">{{ row.name }}</th>
              <td>
                <div class="value">
                  <b>{{ metric(row.market) }}</b><small
                    >{{ formatCount(row.marketCount)
                    }}{{ row.marketCount == null ? '' : '건' }}</small
                  >
                </div>
              </td>
              <td>
                <div class="value">
                  <b>{{ metric(row.bluesky) }}</b><small
                    >{{ formatCount(row.blueskyCount)
                    }}{{ row.blueskyCount == null ? '' : '건' }}</small
                  >
                </div>
              </td>
              <td>
                <div class="value">
                  <b>{{ metric(row.github) }}</b><small
                    >{{ formatCount(row.githubCount)
                    }}{{ row.githubCount == null ? '' : '건' }}</small
                  >
                </div>
              </td>
              <td>
                <div class="value">
                  <b v-if="row.classCount != null && data.classroom.total"
                    >{{ formatCount(row.classCount) }} /
                    {{ formatCount(data.classroom.total) }}명</b
                  >
                  <b v-else>—</b>
                </div>
              </td>
              <td>
                <span class="gap" :class="{ positive: row.gap > 0, negative: row.gap < 0 }">{{
                  gapText(row.gap)
                }}</span>
              </td>
            </tr>
          </tbody>
        </table>
      </div>
      <button
        v-if="rows.length > 5"
        class="quiet-button expand"
        type="button"
        :aria-expanded="expanded"
        @click="expanded = !expanded"
      >
        {{ expanded ? '상위 5개만 보기' : `전체 ${rows.length}개 기술 보기 +` }}
      </button>
      <details class="method">
        <summary>집계 기준 및 데이터 설명</summary>
        <p>
          Bluesky 마지막 집계 {{ formatStamp(data.bluesky.latestBucket) }} KST · GitHub 기준
          {{ formatStamp(data.github.asOf) }} KST<br />
          <strong>시장:</strong> 모집 중 공고 대비 기술 요구 비율<br />
          <strong>우리 반:</strong> 승인·활성 회원 대비 기술 보유 비율<br />
          <strong>Bluesky:</strong> 전체 기술 언급 대비 비중(복수 기술 포함 가능)<br />
          <strong>GitHub:</strong> 전체 이벤트 대비 저장소 주 언어 비중 (미확인
          {{ formatCount(data.github.unknown) }}건 · 미매핑
          {{ formatCount(data.github.unmapped) }}건)<br />
          <strong>—:</strong> 미관측 또는 계산 불가(0이 아님)<br />
          <strong>요구-보유 차이:</strong> 비율 간 차이이며 취업 가능성을 의미하지 않음
        </p>
      </details>
    </WidgetState>
  </BaseCard>
</template>

<style scoped>
.comparison {
  padding: 22px;
  gap: 16px;
  min-width: 0;
}
.intro,
.sub,
.method {
  margin: 0;
  color: var(--color-text-sub);
  font-size: 12px;
  line-height: 1.65;
}
.sources {
  display: flex;
  flex-wrap: wrap;
  gap: 5px 14px;
  font-size: 11px;
  line-height: 1.5;
  color: var(--color-text-sub);
}
.demo {
  color: #955e25;
}
.controls {
  display: flex;
  justify-content: space-between;
  gap: 10px;
  flex-wrap: wrap;
  align-items: center;
}
.search {
  flex: 1;
  min-width: 160px;
  max-width: 280px;
}
.search input,
.sort select {
  width: 100%;
  border: 1px solid var(--color-border);
  border-radius: 8px;
  padding: 8px 10px;
  background: var(--color-card);
  font: inherit;
  font-size: 12px;
  color: var(--color-text);
}
.sort {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 12px;
  color: var(--color-text-sub);
}
.sort select {
  width: auto;
}
.quiet-button {
  border: 1px solid var(--color-border);
  border-radius: 8px;
  padding: 7px 10px;
  background: var(--color-card);
  color: var(--color-text);
  font-size: 12px;
  cursor: pointer;
}
.quiet-button:hover:not(:disabled) {
  border-color: #8b936b;
}
.quiet-button:disabled {
  opacity: 0.5;
  cursor: default;
}
.table-scroll {
  overflow-x: auto;
}
table {
  width: 100%;
  min-width: 670px;
  border-collapse: collapse;
  font-size: 13px;
  font-variant-numeric: tabular-nums;
}
thead {
  background: #f2f2e8;
}
th,
td {
  padding: 11px 9px;
  text-align: left;
  border-bottom: 1px solid var(--color-border);
}
thead th {
  font-size: 12px;
  color: var(--color-text-sub);
}
th small {
  font-weight: 500;
  font-size: 11px;
}
tbody th {
  min-width: 110px;
  font-weight: 650;
}
.value {
  display: flex;
  flex-wrap: wrap;
  gap: 5px;
  align-items: baseline;
}
.value b {
  font-size: 13px;
}
.value small {
  font-size: 11px;
  color: var(--color-text-sub);
}
.gap {
  padding: 4px 7px;
  border-radius: 6px;
  color: var(--color-text-sub);
  font-weight: 650;
  white-space: normal;
  display: inline-block;
  font-size: 11px;
}
.gap.positive {
  color: #936124;
  background: #f5ede1;
}
.gap.negative {
  color: #426d48;
  background: #edf4e9;
}
.expand {
  width: 100%;
}
.method {
  border-top: 1px solid var(--color-border);
  padding-top: 12px;
}
.sr-only {
  position: absolute;
  width: 1px;
  height: 1px;
  overflow: hidden;
  clip-path: inset(50%);
}
@media (max-width: 820px) {
  .comparison {
    padding: 16px;
  }
}
</style>
