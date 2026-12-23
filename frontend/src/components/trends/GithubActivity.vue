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
  expandedLanguages.value ? languageRows.value : languageRows.value.slice(0, 6),
)
const allRepos = computed(() =>
  (data.value?.repos ?? []).filter(
    (r) => /^[\w-]+\/[\w.-]+$/.test(r.name) && !['.', '..'].includes(r.name.split('/')[1]),
  ),
)
const repos = computed(() =>
  allRepos.value.slice(0, props.compact ? 5 : expandedRepos.value ? allRepos.value.length : 4),
)
const known = computed(() => Math.max(0, (data.value?.total ?? 0) - (data.value?.unknown ?? 0)))
const coverage = computed(() => (data.value?.total ? (known.value * 100) / data.value.total : 0))
const maximum = computed(() => Math.max(1, ...languageRows.value.map((r) => r.events || 0)))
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
      <slot name="header-actions" />
    </header>
    <slot name="bluesky" />

    <div class="panels">
      <BaseCard as="section" title="GitHub 언어별 활동" title-tag="h2" class="panel">
        <template #actions>
          <button class="refresh" type="button" :disabled="isLoading" @click="reload">
            ↻ 새로고침
          </button>
        </template>
        <p class="panel-subhead">GH Archive · 최근 24시간 · 직전 24시간 대비</p>
        <p v-if="isLoading" class="no-data">언어별 활동을 불러오고 있어요.</p>
        <p v-else-if="error" class="no-data">언어별 활동을 조회하지 못했어요.</p>
        <p v-else-if="!data?.end" class="no-data">첫 GitHub 집계를 준비하고 있어요.</p>
        <div v-else-if="!languages.length" class="no-data">
          언어를 확인할 수 있는 저장소가 없어요.
        </div>
        <div v-else class="language-chart">
          <div v-for="row in languages" :key="row.language" class="chart-row">
            <strong class="language-name">{{ row.language }}</strong>
            <div
              class="track"
              role="img"
              :aria-label="`${row.language}, 최근 ${format(row.events)}건, 직전 ${format(row.previous)}건`"
              :title="`최근 ${format(row.events)}건 · 직전 ${format(row.previous)}건`"
            >
              <span class="bar current" :style="{ width: barWidth(row.events) }"></span>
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
          v-if="!isLoading && !error && data?.end && languageRows.length > 6"
          class="expand"
          type="button"
          :aria-expanded="expandedLanguages"
          @click="expandedLanguages = !expandedLanguages"
        >
          {{ expandedLanguages ? '상위 6개만 보기' : `전체 ${languageRows.length}개 언어 보기` }}
          <span aria-hidden="true">{{ expandedLanguages ? '−' : '+' }}</span>
        </button>
        <p v-if="!isLoading && !error && data?.end" class="panel-note">
          {{ stamp }} KST · 공개 이벤트 {{ format(data.total) }}건 · 언어 확인율
          {{ coverage.toFixed(1) }}%
        </p>
      </BaseCard>

      <BaseCard as="section" title="GitHub 트렌딩 레포" title-tag="h2" class="panel">
        <p class="panel-subhead">GH Archive · 최근 24시간 새 스타 수</p>
        <p v-if="isLoading" class="no-data">트렌딩 레포를 불러오고 있어요.</p>
        <p v-else-if="error" class="no-data">트렌딩 레포를 조회하지 못했어요.</p>
        <p v-else-if="!data?.end" class="no-data">첫 GitHub 집계를 준비하고 있어요.</p>
        <div v-else-if="!repos.length" class="no-data">해당 기간에 새 스타가 없어요.</div>
        <ol v-else class="repo-list">
          <li v-for="repo in repos" :key="repo.name">
            <a
              class="repo-link"
              :href="'https://github.com/' + repo.name"
              target="_blank"
              rel="noopener noreferrer"
            >
              <div class="repo-data">
                <strong>{{ repo.name }}</strong>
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
          v-if="!isLoading && !error && data?.end && allRepos.length > 4"
          class="expand"
          type="button"
          :aria-expanded="expandedRepos"
          @click="expandedRepos = !expandedRepos"
        >
          {{ expandedRepos ? '상위 4개만 보기' : `전체 ${allRepos.length}개 레포 보기` }}
          <span aria-hidden="true">{{ expandedRepos ? '−' : '+' }}</span>
        </button>
        <p class="panel-note">스타 취소 미반영 · GitHub 공식 트렌딩 순위와 다름</p>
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
  font-size: clamp(22px, 2.4vw, 26px);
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
.panels {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  align-items: stretch;
  gap: 16px;
}
.panel {
  min-width: 0;
  padding: 20px;
  gap: 8px;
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
.language-chart {
  display: flex;
  flex-direction: column;
  min-width: 0;
  gap: 6px;
}
.chart-row {
  display: grid;
  grid-template-columns: minmax(76px, 0.9fr) minmax(0, 4fr) 54px;
  align-items: center;
  gap: 10px;
  padding: 2px 0;
}
.language-name {
  font-size: 13px;
  font-weight: 500;
  overflow-wrap: anywhere;
}
.track {
  background: #f5f5ef;
  border-radius: 10px;
  height: 9px;
  overflow: hidden;
}
.bar {
  display: block;
  height: 100%;
  border-radius: 10px;
}
.current {
  background: var(--color-primary);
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
  background: transparent;
}
.down {
  color: #a24a3e;
  background: transparent;
}
.neutral {
  color: var(--color-text-sub);
  background: transparent;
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
  grid-template-columns: minmax(0, 1fr) auto;
  align-items: center;
  gap: 10px;
  padding: 7px 0;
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
  padding: 6px;
  font-size: 12px;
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
@media (max-width: 850px) {
  .panels {
    grid-template-columns: minmax(0, 1fr);
  }
}
@media (max-width: 640px) {
  .dashboard-head {
    align-items: flex-start;
    flex-wrap: wrap;
  }
  .panel {
    padding: 14px;
  }
  .chart-row {
    grid-template-columns: minmax(65px, 1fr) minmax(0, 3fr) 48px;
    gap: 6px;
  }
  .delta {
    font-size: 11px;
    padding: 2px;
  }
}
</style>
