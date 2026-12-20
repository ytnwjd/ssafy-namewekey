<!-- 기업 상세의 최근 뉴스. 분류 칩으로 거르고, 기사를 누르면 원문을 새 탭으로 연다. -->
<script setup>
import { ExternalLink } from '@lucide/vue'
import Button from 'primevue/button'
import { computed, onBeforeUnmount, ref, watch } from 'vue'

import { fetchCompanyNews } from '@/api/companies'
import BaseCard from '@/components/common/BaseCard.vue'
import { appendNews, NEWS_PAGE_SIZE, newsCategoryChips, newsMeta } from '@/utils/companyNews'
import { formatDateTime } from '@/utils/date'

const props = defineProps({
  companyId: { type: Number, required: true },
})

const items = ref([])
const categoryCounts = ref([])
const count = ref(0)
const category = ref('')
const page = ref(1)
const hasNext = ref(false)
const isLoading = ref(false)
const error = ref(null)
let controller = null

const chips = computed(() => newsCategoryChips(categoryCounts.value))
const isEmpty = computed(() => !isLoading.value && !error.value && items.value.length === 0)

/** 첫 페이지부터 다시 받거나(more = false) 다음 페이지를 붙인다. */
async function load({ more = false } = {}) {
  controller?.abort()
  controller = new AbortController()
  const { signal } = controller
  const nextPage = more ? page.value + 1 : 1

  isLoading.value = true
  error.value = null

  try {
    const data = await fetchCompanyNews(props.companyId, {
      category: category.value,
      page: nextPage,
      pageSize: NEWS_PAGE_SIZE,
      signal,
    })
    items.value = more ? appendNews(items.value, data.results) : data.results
    categoryCounts.value = data.categoryCounts
    count.value = data.count
    page.value = nextPage
    hasNext.value = Boolean(data.next)
  } catch (failure) {
    if (!signal.aborted) {
      error.value = failure
      // 분류를 바꾸다 실패하면 이전 분류 기사가 남지 않게 비운다. 더 보기 실패는 받은 기사를 둔다
      if (!more) {
        items.value = []
        page.value = 1
        hasNext.value = false
      }
    }
  } finally {
    if (!signal.aborted) {
      isLoading.value = false
    }
  }
}

function choose(value) {
  if (category.value !== value) {
    category.value = value
  }
}

watch(
  () => props.companyId,
  () => {
    items.value = []
    categoryCounts.value = []
    category.value = ''
    load()
  },
  { immediate: true },
)

watch(category, () => load())

onBeforeUnmount(() => controller?.abort())
</script>

<template>
  <BaseCard as="section" title="최근 뉴스" title-tag="h2" class="news" aria-label="최근 뉴스">
    <template v-if="categoryCounts.length" #actions>
      <span class="total">{{ chips[0].count.toLocaleString() }}건</span>
    </template>

    <div v-if="categoryCounts.length > 1" class="chips" role="group" aria-label="뉴스 분류">
      <button
        v-for="chip in chips"
        :key="chip.value"
        type="button"
        class="chip"
        :class="{ 'is-active': category === chip.value }"
        :aria-pressed="category === chip.value"
        @click="choose(chip.value)"
      >
        {{ chip.label }} <span class="chip-count">{{ chip.count }}</span>
      </button>
    </div>

    <p v-if="error" class="message" role="alert">
      {{ error.message }}
      <Button label="다시 시도" size="small" text @click="load()" />
    </p>

    <p v-else-if="isEmpty" class="message">아직 모은 기사가 없어요.</p>

    <ul v-if="items.length" class="list">
      <li v-for="item in items" :key="item.id" class="item">
        <a :href="item.url" target="_blank" rel="noopener noreferrer" class="link">
          <span class="title">{{ item.title }}</span>
          <ExternalLink :size="13" class="icon" aria-hidden="true" />
          <span class="sr-only">(새 탭에서 열림)</span>
        </a>
        <p v-if="item.summary" class="summary">{{ item.summary }}</p>
        <p class="meta">
          <span class="category">{{ item.category }}</span>
          <time :datetime="item.publishedAt" :title="formatDateTime(item.publishedAt)">
            {{ newsMeta(item) }}
          </time>
        </p>
      </li>
    </ul>

    <p v-if="isLoading && !items.length" class="message" role="status">기사를 불러오는 중이에요.</p>

    <Button
      v-if="hasNext"
      class="more"
      :label="isLoading ? '불러오는 중' : `더 보기 (${items.length}/${count})`"
      size="small"
      outlined
      :disabled="isLoading"
      @click="load({ more: true })"
    />
  </BaseCard>
</template>

<style scoped>
.total {
  color: var(--color-text-sub);
  font-size: 13px;
}

.chips {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  margin-bottom: 12px;
}

.chip {
  padding: 4px 10px;
  border: 1px solid var(--color-border);
  border-radius: 999px;
  background: var(--color-card);
  color: var(--color-text-sub);
  font: inherit;
  font-size: 13px;
  cursor: pointer;
}

.chip:hover {
  border-color: var(--color-primary);
}

.chip.is-active {
  border-color: var(--color-primary);
  background: var(--color-surface-green);
  color: var(--color-primary-strong);
  font-weight: 600;
}

.chip-count {
  margin-left: 2px;
  font-size: 12px;
  opacity: 0.8;
}

.list {
  display: flex;
  flex-direction: column;
  margin: 0;
  padding: 0;
  list-style: none;
}

.item {
  padding: 12px 0;
  border-top: 1px solid var(--color-border);
}

.item:first-child {
  border-top: 0;
  padding-top: 0;
}

.link {
  display: inline-flex;
  align-items: baseline;
  gap: 4px;
  color: var(--color-text);
  font-weight: 600;
  text-decoration: none;
}

.link:hover .title {
  color: var(--color-primary-strong);
  text-decoration: underline;
}

.icon {
  flex: none;
  color: var(--color-text-sub);
}

.summary {
  display: -webkit-box;
  margin: 4px 0 0;
  overflow: hidden;
  color: var(--color-text-sub);
  font-size: 13px;
  -webkit-box-orient: vertical;
  -webkit-line-clamp: 2;
  line-clamp: 2;
}

.meta {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
  margin: 6px 0 0;
  color: var(--color-text-sub);
  font-size: 12px;
}

.category {
  padding: 1px 8px;
  border-radius: 999px;
  background: var(--color-surface-green);
  color: var(--color-primary-strong);
}

.message {
  display: flex;
  align-items: center;
  gap: 8px;
  margin: 0;
  padding: 8px 0;
  color: var(--color-text-sub);
  font-size: 13px;
}

.more {
  margin-top: 12px;
  width: 100%;
}

.sr-only {
  position: absolute;
  width: 1px;
  height: 1px;
  overflow: hidden;
  clip: rect(0 0 0 0);
  white-space: nowrap;
}
</style>
