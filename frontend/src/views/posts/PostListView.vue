<!-- 자료 공유 목록. 종류 · 태그 · 검색어로 거르고 최신순 · 좋아요순으로 본다. 조건은 주소에 남긴다. -->
<script setup>
import { Eye, Heart, PenLine, Search, X } from '@lucide/vue'
import Button from 'primevue/button'
import InputText from 'primevue/inputtext'
import Paginator from 'primevue/paginator'
import Select from 'primevue/select'
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import { RouterLink, useRoute, useRouter } from 'vue-router'

import { fetchPosts } from '@/api/posts'
import BaseBadge from '@/components/common/BaseBadge.vue'
import BaseTag from '@/components/common/BaseTag.vue'
import { useAuthStore } from '@/stores/auth'
import { formatRelative } from '@/utils/date'
import {
  authorName,
  CATEGORY_OPTIONS,
  categoryLabel,
  ORDERING_OPTIONS,
  PAGE_SIZE,
  parseListQuery,
  toListParams,
  toListQuery,
} from '@/utils/posts'

const route = useRoute()
const router = useRouter()
const auth = useAuthStore()

const items = ref([])
const count = ref(0)
const isLoading = ref(false)
const error = ref('')
const keyword = ref('')

let controller = null

const filters = computed(() => parseListQuery(route.query))
// 루트처럼 반이 없으면 글을 쓸 곳이 없다
const canWrite = computed(() => Boolean(auth.user?.class))
const hasFilter = computed(() =>
  Boolean(filters.value.category || filters.value.tag || filters.value.q),
)

function go(changes) {
  // 조건이 바뀌면 첫 페이지부터 본다
  const next = { ...filters.value, page: 1, ...changes }
  router.push({ name: 'posts', query: toListQuery(next) })
}

async function load() {
  controller?.abort()
  controller = new AbortController()
  const { signal } = controller

  isLoading.value = true
  error.value = ''

  try {
    const data = await fetchPosts(toListParams(filters.value), { signal })
    items.value = data.results
    count.value = data.count
  } catch (failure) {
    if (signal.aborted) {
      return
    }
    // 지금 페이지가 사라졌으면 (글이 지워져 페이지 수가 줄면) 첫 페이지로
    if (failure.status === 404 && filters.value.page > 1) {
      go({ page: 1 })
      return
    }
    items.value = []
    count.value = 0
    error.value = failure.message
  } finally {
    if (!signal.aborted) {
      isLoading.value = false
    }
  }
}

function search() {
  go({ q: keyword.value.trim() })
}

function changePage(event) {
  go({ page: event.page + 1 })
  window.scrollTo({ top: 0 })
}

watch(
  () => route.query,
  () => {
    keyword.value = filters.value.q
    load()
  },
  { immediate: true },
)

onBeforeUnmount(() => controller?.abort())
</script>

<template>
  <section class="page">
    <header class="heading">
      <div>
        <h1>{{ filters.drafts ? '임시 저장한 글' : '자료 공유' }}</h1>
        <p>
          {{
            filters.drafts
              ? '나만 볼 수 있어요. 이어서 쓰고 게시해 보세요.'
              : '우리 반 친구들과 코테 · 면접 · 자소서 자료를 나눠요.'
          }}
        </p>
      </div>
      <div class="heading-actions">
        <Button
          v-if="canWrite"
          :label="filters.drafts ? '전체 글 보기' : '임시 저장 글'"
          severity="secondary"
          outlined
          @click="go({ drafts: !filters.drafts })"
        />
        <RouterLink v-if="canWrite" :to="{ name: 'post-new' }" class="write-link">
          <PenLine :size="16" aria-hidden="true" />
          글쓰기
        </RouterLink>
      </div>
    </header>

    <div class="toolbar">
      <div class="filters" role="group" aria-label="종류">
        <button
          type="button"
          class="filter"
          :aria-pressed="!filters.category"
          @click="go({ category: '' })"
        >
          전체
        </button>
        <button
          v-for="option in CATEGORY_OPTIONS"
          :key="option.value"
          type="button"
          class="filter"
          :aria-pressed="filters.category === option.value"
          @click="go({ category: option.value })"
        >
          {{ option.label }}
        </button>
      </div>

      <div class="search-row">
        <form class="search" role="search" @submit.prevent="search">
          <Search :size="16" class="search-icon" aria-hidden="true" />
          <InputText
            v-model="keyword"
            type="search"
            maxlength="100"
            placeholder="제목 · 본문 검색"
            aria-label="검색어"
          />
        </form>
        <Select
          v-if="!filters.drafts"
          :model-value="filters.ordering"
          :options="ORDERING_OPTIONS"
          option-label="label"
          option-value="value"
          aria-label="정렬"
          @update:model-value="go({ ordering: $event })"
        />
      </div>

      <p v-if="hasFilter" class="active-filters">
        <span v-if="filters.tag" class="chip">
          #{{ filters.tag }}
          <button type="button" aria-label="태그 조건 지우기" @click="go({ tag: '' })">
            <X :size="14" aria-hidden="true" />
          </button>
        </span>
        <span v-if="filters.q" class="chip">
          "{{ filters.q }}"
          <button type="button" aria-label="검색어 지우기" @click="go({ q: '' })">
            <X :size="14" aria-hidden="true" />
          </button>
        </span>
        <span class="count">{{ count }}개</span>
      </p>
    </div>

    <p v-if="error" class="state is-error" role="alert">
      {{ error }}
      <Button label="다시 불러오기" size="small" text @click="load" />
    </p>
    <p v-else-if="isLoading && !items.length" class="state">불러오는 중이에요.</p>
    <div v-else-if="!items.length" class="state">
      <p v-if="filters.drafts">임시 저장한 글이 없어요.</p>
      <p v-else-if="hasFilter">조건에 맞는 글이 없어요.</p>
      <p v-else>아직 올라온 자료가 없어요. 첫 자료를 나눠 보세요.</p>
    </div>

    <ul v-else class="list" :aria-busy="isLoading">
      <li v-for="post in items" :key="post.id" class="item">
        <div class="item-top">
          <BaseBadge>{{ categoryLabel(post.category) }}</BaseBadge>
          <span v-if="post.company" class="company">{{ post.company.name }}</span>
        </div>
        <RouterLink
          :to="
            filters.drafts
              ? { name: 'post-edit', params: { id: post.id } }
              : { name: 'post-detail', params: { id: post.id } }
          "
          class="title"
        >
          {{ post.title }}
        </RouterLink>
        <p v-if="post.excerpt" class="excerpt">{{ post.excerpt }}</p>
        <div v-if="post.tags.length" class="tags">
          <BaseTag
            v-for="tag in post.tags"
            :key="tag"
            :label="tag"
            hash
            :to="{ name: 'posts', query: toListQuery({ ...filters, tag, page: 1, drafts: false }) }"
          />
        </div>
        <p class="meta">
          <span>{{ authorName(post.author) }}</span>
          <span>{{ formatRelative(post.publishedAt ?? post.updatedAt) }}</span>
          <template v-if="!filters.drafts">
            <span class="stat"><Heart :size="14" aria-hidden="true" />{{ post.likeCount }}</span>
            <span class="stat"><Eye :size="14" aria-hidden="true" />{{ post.viewCount }}</span>
          </template>
        </p>
      </li>
    </ul>

    <Paginator
      v-if="count > PAGE_SIZE"
      :first="(filters.page - 1) * PAGE_SIZE"
      :rows="PAGE_SIZE"
      :total-records="count"
      @page="changePage"
    />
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

.page p {
  margin: 0;
}

.heading {
  display: flex;
  flex-wrap: wrap;
  align-items: flex-end;
  justify-content: space-between;
  gap: 16px;
}

h1 {
  margin: 0 0 4px;
  font-size: 24px;
  line-height: 32px;
  font-weight: 700;
}

.heading p,
.count,
.meta,
.company,
.state {
  color: var(--color-text-sub);
}

.heading-actions {
  display: flex;
  gap: 8px;
}

.write-link {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 8px 16px;
  border-radius: var(--radius-control);
  background: var(--color-primary);
  color: #fff;
  font-weight: 700;
  text-decoration: none;
}

.write-link:hover {
  background: var(--color-primary-strong);
}

.write-link:focus-visible {
  outline: 2px solid var(--color-primary-strong);
  outline-offset: 2px;
}

.toolbar {
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.filters {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}

.filter {
  padding: 6px 14px;
  border: 1px solid var(--color-border);
  border-radius: var(--radius-pill);
  background: var(--color-card);
  color: var(--color-text);
  font: inherit;
  cursor: pointer;
}

.filter[aria-pressed='true'] {
  border-color: var(--color-primary-strong);
  background: var(--color-surface-green);
  color: var(--color-primary-strong);
  font-weight: 700;
}

.filter:focus-visible {
  outline: 2px solid var(--color-primary-strong);
  outline-offset: 2px;
}

.search-row {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}

.search {
  position: relative;
  flex: 1 1 240px;
}

.search :deep(input) {
  width: 100%;
  padding-left: 36px;
}

.search-icon {
  position: absolute;
  top: 50%;
  left: 12px;
  transform: translateY(-50%);
  color: var(--color-text-sub);
}

.active-filters {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
}

.chip {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  padding: 2px 4px 2px 10px;
  border-radius: var(--radius-pill);
  background: var(--color-surface-green);
  color: var(--color-primary-strong);
}

.chip button {
  display: inline-flex;
  padding: 2px;
  border: 0;
  border-radius: 50%;
  background: none;
  color: inherit;
  cursor: pointer;
}

.state {
  padding: 48px 0;
  text-align: center;
}

.state.is-error {
  color: var(--color-danger);
}

.list {
  display: flex;
  flex-direction: column;
  gap: 12px;
  margin: 0;
  padding: 0;
  list-style: none;
}

/* 다른 페이지 · 조건을 불러오는 동안 이전 목록을 흐리게 둔다 */
.list[aria-busy='true'] {
  opacity: 0.5;
  transition: opacity 0.15s;
}

.item {
  display: flex;
  flex-direction: column;
  gap: 8px;
  padding: 16px 20px;
  border: 1px solid var(--color-border);
  border-radius: var(--radius-card);
  background: var(--color-card);
}

.item-top {
  display: flex;
  align-items: center;
  gap: 8px;
}

.title {
  color: var(--color-text);
  font-size: 16px;
  line-height: 24px;
  font-weight: 700;
  text-decoration: none;
  overflow-wrap: anywhere;
}

.title:hover {
  color: var(--color-primary-strong);
  text-decoration: underline;
}

.excerpt {
  display: -webkit-box;
  overflow: hidden;
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
  overflow-wrap: anywhere;
}

.tags {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}

.meta {
  display: flex;
  flex-wrap: wrap;
  gap: 12px;
  font-size: 13px;
}

.stat {
  display: inline-flex;
  align-items: center;
  gap: 4px;
}
</style>
