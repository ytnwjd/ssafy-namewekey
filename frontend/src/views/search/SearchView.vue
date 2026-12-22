<!-- 통합 검색 결과. 헤더 검색창에서 들어온다. 전체 탭은 종류마다 앞의 3개, 종류 탭은 10개씩 페이지로 본다.
     검색어 · 탭 · 페이지는 주소(?q=&type=&page=)가 기준이라 새로고침 · 뒤로 가기에도 같은 결과를 본다. -->
<script setup>
import Button from 'primevue/button'
import Paginator from 'primevue/paginator'
import { computed } from 'vue'
import { RouterLink, useRoute, useRouter } from 'vue-router'

import SearchBox from '@/components/search/SearchBox.vue'
import SearchResultItem from '@/components/search/SearchResultItem.vue'
import { useSearchResults } from '@/composables/useSearchResults'
import {
  kindLabel,
  PAGE_SIZE,
  parseSearchQuery,
  SEARCH_KINDS,
  SEARCH_TABS,
  searchErrorMessage,
  toSearchQuery,
} from '@/utils/search'

const route = useRoute()
const router = useRouter()

const filters = computed(() => parseSearchQuery(route.query))
const isOverview = computed(() => filters.value.type === 'all')

const { sections, results, count, totalCount, isLoading, error, load, tabCount } =
  useSearchResults(filters)

const isEmpty = computed(() =>
  isOverview.value ? totalCount.value === 0 : results.value.length === 0 && count.value === 0,
)

function tabLink(type) {
  return { name: 'search', query: toSearchQuery({ q: filters.value.q, type }) }
}

function goToPage(page) {
  router.push({ name: 'search', query: toSearchQuery({ ...filters.value, page }) })
  window.scrollTo({ top: 0 })
}
</script>

<template>
  <section class="page">
    <div class="heading">
      <h1 v-if="filters.q">
        <span class="keyword">"{{ filters.q }}"</span>
        검색 결과
      </h1>
      <h1 v-else>통합 검색</h1>
      <p>위키 · 자료 · 공고를 한 번에 찾아요. 내 반 자료와 개인 위키, 전체 기업 위키에서 찾아요.</p>
    </div>

    <SearchBox class="search-box" />

    <template v-if="filters.q">
      <nav class="tabs" aria-label="검색 결과 종류">
        <RouterLink
          v-for="tab in SEARCH_TABS"
          :key="tab.value"
          :to="tabLink(tab.value)"
          class="tab"
          :class="{ 'is-active': filters.type === tab.value }"
          :aria-current="filters.type === tab.value ? 'page' : undefined"
        >
          {{ tab.label }}
          <span v-if="tabCount(tab.value) !== ''" class="tab-count">
            {{ tabCount(tab.value).toLocaleString() }}
          </span>
        </RouterLink>
      </nav>

      <p v-if="isLoading" class="status" role="status">찾는 중이에요.</p>

      <div v-else-if="error" class="message" role="alert">
        <p>{{ searchErrorMessage(error) }}</p>
        <Button label="다시 시도" @click="load" />
      </div>

      <div v-else-if="isEmpty" class="message" role="status">
        <p>
          "{{ filters.q }}"(으)로 찾은
          {{ isOverview ? '결과가' : `${kindLabel(filters.type)}가` }} 없어요.
        </p>
        <p class="hint">다른 단어로 찾거나 띄어쓰기를 바꿔 보세요.</p>
      </div>

      <!-- 전체 탭: 종류마다 앞의 몇 개 -->
      <template v-else-if="isOverview">
        <template v-for="kind in SEARCH_KINDS" :key="kind.value">
          <section v-if="sections[kind.value]?.count" class="group">
            <div class="group-head">
              <h2>
                {{ kind.label }}
                <span class="group-count">{{ sections[kind.value].count.toLocaleString() }}</span>
              </h2>
              <RouterLink :to="tabLink(kind.value)" class="more">
                {{ kind.label }} 결과 더 보기
              </RouterLink>
            </div>
            <ul class="list">
              <li v-for="item in sections[kind.value].results" :key="item.id">
                <SearchResultItem :kind="kind.value" :item="item" />
              </li>
            </ul>
          </section>
        </template>
      </template>

      <!-- 종류 탭: 페이지 단위 -->
      <template v-else>
        <p class="status" role="status">
          {{ kindLabel(filters.type) }} {{ count.toLocaleString() }}건
        </p>
        <ul v-if="results.length" class="list group">
          <li v-for="item in results" :key="item.id">
            <SearchResultItem :kind="filters.type" :item="item" />
          </li>
        </ul>
        <!-- 권한으로 빠진 결과만 남은 페이지 -->
        <div v-else class="message">
          <p>이 페이지에는 볼 수 있는 결과가 없어요.</p>
        </div>
        <Paginator
          v-if="count > PAGE_SIZE"
          :first="(filters.page - 1) * PAGE_SIZE"
          :rows="PAGE_SIZE"
          :total-records="count"
          @page="goToPage($event.page + 1)"
        />
      </template>
    </template>

    <div v-else class="message">
      <p>위쪽 검색창에 찾고 싶은 단어를 입력해 주세요.</p>
    </div>
  </section>
</template>

<style scoped>
.page {
  display: flex;
  flex-direction: column;
  gap: 16px;
  font-size: 14px;
  line-height: 20px;
}

.search-box {
  max-width: 560px;
}

.page p {
  margin: 0;
}

h1 {
  margin: 0 0 4px;
  font-size: 24px;
  line-height: 32px;
  font-weight: 700;
  overflow-wrap: anywhere;
}

.keyword {
  color: var(--color-primary-strong);
}

.heading p,
.status,
.hint {
  color: var(--color-text-sub);
}

.tabs {
  display: flex;
  gap: 24px;
  border-bottom: 1px solid var(--color-border);
}

.tab {
  display: flex;
  align-items: center;
  gap: 6px;
  padding: 10px 0;
  color: var(--color-text-sub);
  text-decoration: none;
  white-space: nowrap;
}

.tab:hover {
  color: var(--color-primary-strong);
}

.tab.is-active {
  color: var(--color-primary-strong);
  font-weight: 700;
  box-shadow: inset 0 -2px 0 var(--color-primary-strong);
}

.tab:focus-visible,
.more:focus-visible {
  outline: 2px solid var(--color-primary-strong);
  outline-offset: 2px;
}

.tab-count,
.group-count {
  color: var(--color-text-sub);
  font-size: 13px;
  font-weight: 500;
}

.message {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 8px;
  padding: 48px 16px;
  border: 1px solid var(--color-border);
  border-radius: var(--radius-card);
  background: var(--color-card);
  text-align: center;
}

.message .p-button {
  margin-top: 8px;
}

.group {
  padding: 8px;
  border: 1px solid var(--color-border);
  border-radius: var(--radius-card);
  background: var(--color-card);
  box-shadow: var(--shadow-card);
}

.group-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  padding: 8px 8px 4px;
}

h2 {
  display: flex;
  align-items: baseline;
  gap: 6px;
  margin: 0;
  font-size: 16px;
  line-height: 24px;
  font-weight: 700;
}

.more {
  color: var(--color-primary-strong);
  font-size: 13px;
  text-decoration: none;
}

.more:hover {
  text-decoration: underline;
}

.list {
  display: flex;
  flex-direction: column;
  margin: 0;
  padding: 0;
  list-style: none;
}

.list > li + li {
  border-top: 1px solid var(--color-border);
}
</style>
