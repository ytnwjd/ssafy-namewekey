<script setup>
import { computed, ref } from 'vue'
import { RouterLink } from 'vue-router'
import client from '@/api/client'
import BaseCard from '@/components/common/BaseCard.vue'
import WidgetState from '@/components/main/WidgetState.vue'
import { useWidgetData } from '@/composables/useWidgetData'

const props = defineProps({ compact: Boolean })
const { data, isLoading, error, reload } = useWidgetData((signal) =>
  client.get('/trends/github/', { signal }),
)
const expandedLanguages = ref(false)
const expandedRepos = ref(false)
const format = (n) => Number(n || 0).toLocaleString('ko-KR')
const percent = (v) => (v == null ? '—' : `${v > 0 ? '+' : ''}${v}%`)
const languageRows = computed(() =>
  [...(data.value?.languages ?? [])].sort((a, b) => b.events - a.events),
)
const languages = computed(() =>
  expandedLanguages.value ? languageRows.value : languageRows.value.slice(0, 8),
)
const allRepos = computed(() =>
  (data.value?.repos ?? []).filter(
    (r) => /^[\w-]+\/[\w.-]+$/.test(r.name) && !['.', '..'].includes(r.name.split('/')[1]),
  ),
)
const repos = computed(() =>
  allRepos.value.slice(0, props.compact ? 5 : expandedRepos.value ? 20 : 5),
)
const known = computed(() => Math.max(0, (data.value?.total ?? 0) - (data.value?.unknown ?? 0)))
const coverage = computed(() => (data.value?.total ? (known.value * 100) / data.value.total : 0))
const maximum = computed(() =>
  Math.max(1, ...languageRows.value.flatMap((r) => [r.events || 0, r.previous || 0])),
)
const barWidth = (n) => `${(Math.max(0, Number(n || 0)) / maximum.value) * 100}%`
const stamp = computed(
  () =>
    data.value?.end &&
    new Intl.DateTimeFormat('ko-KR', {
      timeZone: 'Asia/Seoul',
      year: 'numeric',
      month: 'long',
      day: 'numeric',
      hour: '2-digit',
      minute: '2-digit',
      hourCycle: 'h23',
    }).format(new Date(data.value.end)),
)
const leadingLanguage = computed(() => languageRows.value[0])
const trendClass = (n) => (n == null || n === 0 ? 'neutral' : n > 0 ? 'up' : 'down')
</script>

<template>
  <section v-if="!compact" class="github-dashboard" aria-labelledby="github-heading">
    <header class="dashboard-head">
      <div>
        <h1 id="github-heading">개발자 기술 트렌드</h1>
        <p class="dashboard-description">
          개발자들의 기술 관심도, 실제 개발 활동과 채용 시장 수요를 비교해요.
        </p>
      </div>
      <button class="refresh" type="button" :disabled="isLoading" @click="reload">
        ↻ GitHub 새로고침
      </button>
    </header>
    <slot name="bluesky" />
    <WidgetState
      v-if="isLoading || error || data?.end"
      :is-loading="isLoading"
      :error="error"
      :is-empty="!data?.end"
      empty-text="첫 GitHub 집계를 준비하고 있어요."
      @retry="reload"
    >
      <div class="period">
        <span
          >GitHub · 집계 기준 <strong>{{ stamp }} KST</strong></span
        >
        <span>최근 24시간 · 직전 24시간 비교</span>
      </div>
      <div class="metrics">
        <article class="metric primary-metric">
          <span class="metric-label">전체 공개 이벤트</span>
          <strong class="metric-value">{{ format(data.total) }}<small>건</small></strong>
          <span class="metric-detail">최근 24시간 GitHub 활동</span>
        </article>
        <article class="metric">
          <div class="coverage-layout">
            <div>
              <span class="metric-label">언어 확인율</span>
              <strong class="metric-value">{{ coverage.toFixed(1) }}<small>%</small></strong>
              <span class="metric-detail"
                >확인 {{ format(known) }} / 미확인 {{ format(data.unknown) }}</span
              >
            </div>
            <div
              class="coverage-ring"
              role="img"
              :aria-label="`언어 확인율 ${coverage.toFixed(1)}%`"
              :style="{ '--coverage': `${coverage}%` }"
            >
              <span></span>
            </div>
          </div>
        </article>
        <article class="metric">
          <span class="metric-label">가장 활발한 언어</span>
          <strong class="metric-value language-value">{{
            leadingLanguage?.language ?? '—'
          }}</strong>
          <div v-if="leadingLanguage" class="metric-detail">
            {{ format(leadingLanguage.events) }}건
            <span class="delta" :class="trendClass(leadingLanguage.change)">{{
              percent(leadingLanguage.change)
            }}</span>
          </div>
        </article>
      </div>
    </WidgetState>

    <div class="panels">
      <BaseCard as="section" title="GitHub 언어별 활동" title-tag="h2" class="panel">
        <div class="panel-subhead">
          <span>저장소 주 언어별 공개 이벤트 수</span>
          <div class="legend" aria-label="그래프 범례">
            <span><i class="current-key"></i> 최근 24시간</span>
            <span><i class="previous-key"></i> 직전 24시간</span>
          </div>
        </div>
        <p v-if="isLoading" class="no-data">언어별 활동을 불러오고 있어요.</p>
        <p v-else-if="error" class="no-data">언어별 활동을 조회하지 못했어요.</p>
        <p v-else-if="!data?.end" class="no-data">첫 GitHub 집계를 준비하고 있어요.</p>
        <div v-else-if="!languages.length" class="no-data">
          언어를 확인할 수 있는 저장소가 없어요.
        </div>
        <div v-else class="language-chart">
          <div class="chart-head"><span>언어</span><span>이벤트</span><span>증감률</span></div>
          <div v-for="row in languages" :key="row.language" class="chart-row">
            <div class="bar-cell">
              <strong>{{ row.language }}</strong>
              <div
                class="bar-pair"
                role="img"
                :aria-label="`${row.language}, 최근 ${format(row.events)}건, 직전 ${format(row.previous)}건`"
              >
                <div class="track">
                  <span class="bar current" :style="{ width: barWidth(row.events) }"></span>
                </div>
                <div class="track">
                  <span class="bar previous" :style="{ width: barWidth(row.previous) }"></span>
                </div>
              </div>
            </div>
            <div class="event-cell">
              <strong>{{ format(row.events) }}</strong><span>{{ format(row.previous) }}</span>
            </div>
            <span
              class="delta"
              :class="trendClass(row.change)"
              :title="row.change == null ? '직전 활동 없음' : ''"
              >{{ percent(row.change) }}</span
            >
          </div>
        </div>
        <button
          v-if="!isLoading && !error && data?.end && languageRows.length > 8"
          class="expand"
          type="button"
          :aria-expanded="expandedLanguages"
          @click="expandedLanguages = !expandedLanguages"
        >
          {{ expandedLanguages ? '상위 8개만 보기' : `전체 ${languageRows.length}개 언어 보기` }}
          <span aria-hidden="true">{{ expandedLanguages ? '−' : '+' }}</span>
        </button>
      </BaseCard>

      <BaseCard as="section" title="GitHub 트렌딩 레포" title-tag="h2" class="panel">
        <div class="panel-subhead">최근 24시간 새로 받은 스타 수</div>
        <p v-if="isLoading" class="no-data">트렌딩 레포를 불러오고 있어요.</p>
        <p v-else-if="error" class="no-data">트렌딩 레포를 조회하지 못했어요.</p>
        <p v-else-if="!data?.end" class="no-data">첫 GitHub 집계를 준비하고 있어요.</p>
        <div v-else-if="!repos.length" class="no-data">해당 기간에 새 스타가 없어요.</div>
        <ol v-else class="repo-list">
          <li v-for="(repo, index) in repos" :key="repo.name">
            <a
              class="repo-link"
              :href="'https://github.com/' + repo.name"
              target="_blank"
              rel="noopener noreferrer"
            >
              <span class="rank" :class="{ first: index === 0 }">{{ index + 1 }}</span>
              <div class="repo-data">
                <span class="owner">{{ repo.name.split('/')[0] }}</span>
                <strong>{{ repo.name.split('/')[1] }}</strong>
                <span class="repo-language"
                  ><span class="language-dot" :class="{ unidentified: !repo.language }"></span
                  >{{ repo.language || '언어 미확인' }}</span
                >
              </div>
              <div class="stars"><span aria-hidden="true">★</span> {{ format(repo.stars) }}</div>
            </a>
          </li>
        </ol>
        <button
          v-if="!isLoading && !error && data?.end && allRepos.length > 5"
          class="expand"
          type="button"
          :aria-expanded="expandedRepos"
          @click="expandedRepos = !expandedRepos"
        >
          {{ expandedRepos ? '상위 5개만 보기' : `전체 ${allRepos.length}개 레포 보기` }}
          <span aria-hidden="true">{{ expandedRepos ? '−' : '+' }}</span>
        </button>
        <p class="panel-note">스타 취소는 반영하지 않으며 GitHub 공식 트렌딩 순위와는 달라요.</p>
      </BaseCard>
    </div>
    <slot name="comparison" />
  </section>

  <BaseCard v-else as="section" title="GitHub 트렌딩 레포" title-tag="h2" class="compact-card">
    <template #actions>
      <RouterLink class="more-link" to="/trends"
        >전체 보기 <span aria-hidden="true">›</span></RouterLink
      >
    </template>
    <WidgetState
      :is-loading="isLoading"
      :error="error"
      :is-empty="!data?.end"
      empty-text="첫 GitHub 집계를 준비하고 있어요."
      @retry="reload"
    >
      <div class="compact-period">최근 24시간 새 스타 · {{ stamp }} 기준</div>
      <p v-if="!repos.length" class="no-data">해당 기간에 새 스타가 없어요.</p>
      <ol v-else class="repo-list compact-list">
        <li v-for="(repo, index) in repos" :key="repo.name">
          <a
            class="repo-link"
            :href="'https://github.com/' + repo.name"
            target="_blank"
            rel="noopener noreferrer"
          >
            <span class="rank" :class="{ first: index === 0 }">{{ index + 1 }}</span>
            <div class="repo-data">
              <strong>{{ repo.name.split('/')[1] }}</strong>
              <span class="owner"
                >{{ repo.name.split('/')[0] }} · {{ repo.language || '언어 미확인' }}</span
              >
            </div>
            <div class="stars"><span aria-hidden="true">★</span> {{ format(repo.stars) }}</div>
          </a>
        </li>
      </ol>
    </WidgetState>
  </BaseCard>
</template>

<style scoped>
.github-dashboard {
  display: flex;
  flex-direction: column;
  gap: 18px;
  min-width: 0;
  color: var(--color-text);
}
.dashboard-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 16px;
}
.dashboard-description {
  margin: 6px 0 0;
  color: var(--color-text-sub);
  font-size: 13px;
  line-height: 1.6;
}
h1 {
  margin: 6px 0 0;
  font-size: clamp(23px, 3vw, 32px);
  line-height: 1.25;
  letter-spacing: -0.04em;
}
.refresh,
.expand {
  font: inherit;
  color: var(--color-primary-strong);
  cursor: pointer;
}
.refresh {
  padding: 9px 13px;
  border: 1px solid var(--color-border);
  background: var(--color-card);
  border-radius: var(--radius-control);
  font-size: 13px;
  white-space: nowrap;
}
.refresh:disabled {
  opacity: 0.6;
  cursor: default;
}
.refresh:hover:not(:disabled),
.expand:hover {
  background: #f7f7ec;
}
.period {
  display: flex;
  flex-wrap: wrap;
  justify-content: space-between;
  gap: 6px 12px;
  font-size: 12px;
  color: var(--color-text-sub);
}
.period strong {
  color: var(--color-text);
  font-weight: 600;
}
.metrics {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 12px;
}
.metric {
  display: flex;
  flex-direction: column;
  justify-content: center;
  gap: 7px;
  min-width: 0;
  min-height: 108px;
  padding: 16px;
  border: 1px solid var(--color-border);
  border-radius: var(--radius-card);
  background: var(--color-card);
}
.primary-metric {
  background: var(--color-surface-green);
  border-color: var(--color-border);
  color: var(--color-primary-strong);
}
.metric-label {
  font-size: 13px;
  font-weight: 600;
  color: var(--color-text-sub);
}
.metric-value {
  font-size: clamp(22px, 3vw, 32px);
  line-height: 1.25;
  letter-spacing: -0.04em;
  font-variant-numeric: tabular-nums;
  overflow-wrap: anywhere;
}
.metric-value small {
  font-size: 15px;
  font-weight: 500;
  margin-left: 3px;
}
.metric-detail {
  color: var(--color-text-sub);
  font-size: 12px;
  line-height: 1.5;
}
.primary-metric .metric-label,
.primary-metric .metric-detail {
  color: var(--color-text-sub);
}
.language-value {
  font-size: clamp(21px, 2.5vw, 29px);
}
.coverage-layout {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
}
.coverage-layout > div:first-child {
  display: flex;
  flex-direction: column;
  gap: 7px;
  min-width: 0;
}
.coverage-ring {
  flex: none;
  display: grid;
  place-items: center;
  width: 58px;
  aspect-ratio: 1;
  border-radius: 50%;
  background: conic-gradient(var(--color-primary) 0 var(--coverage), #ecece2 var(--coverage) 100%);
}
.coverage-ring span {
  width: 42px;
  aspect-ratio: 1;
  border-radius: 50%;
  background: var(--color-card);
}
.panels {
  display: grid;
  grid-template-columns: minmax(0, 1.2fr) minmax(0, 1fr);
  align-items: start;
  gap: 16px;
}
.panel {
  min-width: 0;
  padding: 20px;
}
.panel-subhead {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  font-size: 12px;
  color: var(--color-text-sub);
}
.legend {
  display: flex;
  gap: 9px;
  flex-wrap: wrap;
}
.legend span {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  white-space: nowrap;
}
.legend i {
  width: 9px;
  height: 9px;
  border-radius: 2px;
}
.current-key {
  background: var(--color-primary);
}
.previous-key {
  background: #d8dbca;
}
.language-chart {
  display: flex;
  flex-direction: column;
  min-width: 0;
}
.chart-head,
.chart-row {
  display: grid;
  align-items: center;
  grid-template-columns: minmax(0, 1fr) 70px 67px;
  text-align: right;
  gap: 10px;
}
.chart-head {
  padding: 6px 0;
  color: var(--color-text-sub);
  font-size: 11px;
}
.chart-head span:first-child,
.bar-cell {
  text-align: left;
}
.chart-row {
  padding: 10px 0;
  border-top: 1px solid var(--color-border);
  font-size: 13px;
}
.bar-cell {
  display: flex;
  flex-direction: column;
  min-width: 0;
  gap: 7px;
}
.bar-cell strong {
  font-size: 13px;
  overflow-wrap: anywhere;
}
.bar-pair {
  display: flex;
  flex-direction: column;
  gap: 3px;
}
.track {
  background: #f5f5ef;
  border-radius: 3px;
  height: 7px;
  overflow: hidden;
}
.bar {
  display: block;
  height: 100%;
  border-radius: 3px;
}
.current {
  background: var(--color-primary);
}
.previous {
  background: #d8dbca;
}
.event-cell {
  display: flex;
  flex-direction: column;
  gap: 3px;
  font-variant-numeric: tabular-nums;
}
.event-cell span {
  color: var(--color-text-sub);
  font-size: 11px;
}
.delta {
  display: inline-block;
  justify-self: end;
  font-size: 12px;
  font-weight: 600;
  padding: 4px 6px;
  border-radius: 6px;
  white-space: nowrap;
  font-variant-numeric: tabular-nums;
}
.up {
  color: #336342;
  background: #e9f2e6;
}
.down {
  color: #a24a3e;
  background: #fceee9;
}
.neutral {
  color: var(--color-text-sub);
  background: #f1f1eb;
}
.repo-list {
  list-style: none;
  padding: 0;
  margin: 0;
}
.repo-list li + li {
  border-top: 1px solid var(--color-border);
}
.repo-link {
  display: grid;
  grid-template-columns: 30px minmax(0, 1fr) auto;
  align-items: center;
  gap: 10px;
  padding: 13px 0;
  color: var(--color-text);
  text-decoration: none;
  border-radius: 7px;
}
.repo-link:hover {
  color: var(--color-primary-strong);
  background: #fafaf4;
}
.repo-link:hover strong {
  text-decoration: underline;
}
.rank {
  display: grid;
  place-items: center;
  width: 29px;
  height: 29px;
  border-radius: 8px;
  background: #f3f3eb;
  color: var(--color-text-sub);
  font-size: 12px;
  font-weight: 700;
  font-variant-numeric: tabular-nums;
}
.rank.first {
  background: var(--color-surface-green);
  color: var(--color-primary-strong);
}
.repo-data {
  display: flex;
  flex-direction: column;
  gap: 4px;
  min-width: 0;
}
.repo-data strong {
  font-size: 14px;
  overflow-wrap: anywhere;
}
.owner,
.repo-language {
  color: var(--color-text-sub);
  font-size: 11px;
  overflow-wrap: anywhere;
}
.repo-language {
  display: flex;
  align-items: center;
  gap: 4px;
}
.language-dot {
  width: 7px;
  height: 7px;
  flex: none;
  border-radius: 50%;
  background: var(--color-primary-light);
}
.unidentified {
  background: #c9c9c0;
}
.stars {
  font-size: 13px;
  font-weight: 700;
  white-space: nowrap;
  font-variant-numeric: tabular-nums;
}
.stars span {
  color: var(--color-accent-strong);
}
.expand {
  display: flex;
  justify-content: center;
  align-items: center;
  gap: 7px;
  border: 1px solid var(--color-border);
  background: var(--color-card);
  border-radius: var(--radius-control);
  padding: 10px;
  font-size: 13px;
  font-weight: 600;
}
.panel-note,
.compact-period,
.no-data {
  color: var(--color-text-sub);
  font-size: 12px;
  line-height: 1.55;
  margin: 0;
}
.panel-note {
  border-top: 1px solid var(--color-border);
  padding-top: 10px;
}
.more-link {
  color: var(--color-primary-strong);
  font-size: 12px;
  text-decoration: none;
  white-space: nowrap;
}
.more-link:hover {
  text-decoration: underline;
}
.compact-list .repo-link {
  grid-template-columns: 25px minmax(0, 1fr) auto;
  padding: 10px 0;
  gap: 8px;
}
.compact-list .rank {
  width: 25px;
  height: 25px;
}
.compact-list .repo-data strong {
  font-size: 13px;
}
.compact-list .stars {
  font-size: 12px;
}
button:focus-visible,
a:focus-visible {
  outline: 2px solid var(--color-primary);
  outline-offset: 3px;
}
@media (max-width: 980px) {
  .panels {
    grid-template-columns: minmax(0, 1fr);
  }
  .metrics {
    gap: 8px;
  }
  .metric {
    padding: 14px;
  }
  .coverage-ring {
    width: 44px;
  }
  .coverage-ring span {
    width: 32px;
  }
}
@media (max-width: 640px) {
  .metrics {
    grid-template-columns: 1fr 1fr;
  }
  .primary-metric {
    grid-column: 1 / -1;
  }
  .metric {
    min-height: 100px;
  }
  .coverage-ring {
    display: none;
  }
  .panel {
    padding: 13px;
  }
  .chart-head,
  .chart-row {
    grid-template-columns: minmax(0, 1fr) 52px 58px;
    gap: 7px;
  }
  .delta {
    font-size: 11px;
    padding: 4px;
  }
  .dashboard-head {
    align-items: start;
  }
}
</style>
