<!-- 같은 섹션의 두 버전 비교. 제목 변경과 본문을 줄 단위로 보여 준다 (지운 줄은 빨강, 더한 줄은 초록). -->
<script setup>
import { ArrowLeft } from '@lucide/vue'
import Button from 'primevue/button'
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import { RouterLink, useRoute } from 'vue-router'

import { fetchWikiCompare } from '@/api/wiki'
import { formatDateTime } from '@/utils/date'
import { diffStats, lineDiff } from '@/utils/diff'
import { revisionEditorName } from '@/utils/wiki'

const route = useRoute()

const compare = ref(null)
const isLoading = ref(false)
const error = ref(null)

const documentId = computed(() => Number(route.params.id))
const fromId = computed(() => Number(route.query.from))
const toId = computed(() => Number(route.query.to))

// 한쪽이라도 본문이 없으면(숨긴 버전 · 숨긴 섹션) diff를 그리지 않는다
const canDiff = computed(
  () => compare.value && compare.value.from.body !== null && compare.value.to.body !== null,
)
const lines = computed(() =>
  canDiff.value ? lineDiff(compare.value.from.body, compare.value.to.body) : [],
)
const stats = computed(() => diffStats(lines.value))
const headingChanged = computed(
  () =>
    compare.value &&
    compare.value.from.heading !== null &&
    compare.value.to.heading !== null &&
    compare.value.from.heading !== compare.value.to.heading,
)

const historyLocation = computed(() => ({
  name: 'wiki-history',
  params: { id: documentId.value },
  query: compare.value ? { section: compare.value.section.id } : {},
}))

let controller = null

async function load() {
  controller?.abort()
  controller = new AbortController()
  isLoading.value = true
  error.value = null

  try {
    compare.value = await fetchWikiCompare(documentId.value, fromId.value, toId.value, {
      signal: controller.signal,
    })
  } catch (failure) {
    if (failure.code !== 'REQUEST_CANCELED') {
      error.value = failure
    }
  } finally {
    isLoading.value = false
  }
}

function hiddenReason(revision) {
  return revision.isHidden
    ? '숨긴 버전이라 내용을 볼 수 없어요.'
    : '숨긴 섹션이라 내용을 볼 수 없어요.'
}

watch([documentId, fromId, toId], load, { immediate: true })
onBeforeUnmount(() => controller?.abort())
</script>

<template>
  <div class="compare">
    <RouterLink :to="historyLocation" class="back">
      <ArrowLeft :size="16" aria-hidden="true" />
      편집 이력으로
    </RouterLink>

    <div v-if="error" class="message" role="alert">
      <p>{{ error.message }}</p>
      <Button label="다시 시도" size="small" @click="load" />
    </div>

    <p v-else-if="!compare" class="message">{{ isLoading ? '버전을 불러오는 중이에요.' : '' }}</p>

    <template v-else>
      <header class="heading">
        <h1>{{ compare.section.heading }} 버전 비교</h1>

        <dl class="versions">
          <div v-for="side in ['from', 'to']" :key="side" class="version" :class="side">
            <dt>v{{ compare[side].version }}</dt>
            <dd>
              {{ revisionEditorName(compare[side]) }} ·
              <time :datetime="compare[side].createdAt">
                {{ formatDateTime(compare[side].createdAt) }}
              </time>
              <span v-if="compare[side].summary" class="summary">
                “{{ compare[side].summary }}”
              </span>
            </dd>
          </div>
        </dl>
      </header>

      <p v-if="headingChanged" class="heading-change">
        제목:
        <del>{{ compare.from.heading }}</del>
        →
        <ins>{{ compare.to.heading }}</ins>
      </p>

      <template v-if="canDiff">
        <p class="stats">
          <span class="added">+{{ stats.added }}줄</span>
          <span class="removed">-{{ stats.removed }}줄</span>
        </p>

        <p v-if="!stats.added && !stats.removed" class="message">본문은 바뀐 곳이 없어요.</p>

        <table v-else class="diff" aria-label="본문 비교">
          <tbody>
            <tr v-for="(line, index) in lines" :key="index" :class="line.type">
              <td class="number">{{ line.oldLine ?? '' }}</td>
              <td class="number">{{ line.newLine ?? '' }}</td>
              <!-- 색만으로 구분하지 않게 기호를 같이 둔다 -->
              <td class="sign">
                {{ line.type === 'add' ? '+' : line.type === 'remove' ? '-' : '' }}
              </td>
              <td class="text">{{ line.text }}</td>
            </tr>
          </tbody>
        </table>
      </template>

      <p v-else class="message">
        {{ hiddenReason(compare.from.body === null ? compare.from : compare.to) }}
      </p>
    </template>
  </div>
</template>

<style scoped>
.compare {
  display: flex;
  flex-direction: column;
  gap: 16px;
  font-size: 14px;
  line-height: 20px;
}

.back {
  display: inline-flex;
  align-items: center;
  align-self: flex-start;
  gap: 4px;
  color: var(--color-text-sub);
  text-decoration: none;
}

.message {
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  gap: 8px;
  margin: 0;
  color: var(--color-text-sub);
}

.message p {
  margin: 0;
}

h1 {
  margin: 0 0 8px;
  font-size: 24px;
  line-height: 32px;
}

.versions {
  display: flex;
  flex-wrap: wrap;
  gap: 8px 24px;
  margin: 0;
}

.version {
  display: flex;
  gap: 6px;
}

.version dt {
  font-family: var(--font-mono);
  font-weight: 700;
}

.version.from dt {
  color: var(--color-danger);
}

.version.to dt {
  color: var(--color-primary-strong);
}

.version dd {
  margin: 0;
  color: var(--color-text-sub);
}

.summary {
  margin-left: 4px;
  color: var(--color-text);
}

.heading-change {
  margin: 0;
}

del {
  background: #fbe3e0;
}

ins {
  background: #e6efcc;
  text-decoration: none;
}

.stats {
  display: flex;
  gap: 12px;
  margin: 0;
  font-family: var(--font-mono);
  font-size: 13px;
}

.added {
  color: var(--color-primary-strong);
}

.removed {
  color: var(--color-danger);
}

.diff {
  width: 100%;
  overflow: hidden;
  border: 1px solid var(--color-border);
  border-radius: var(--radius-control);
  border-collapse: separate;
  border-spacing: 0;
  font-family: var(--font-mono);
  font-size: 13px;
  line-height: 20px;
}

.diff td {
  padding: 0 8px;
  vertical-align: top;
}

.number {
  width: 1%;
  color: var(--color-text-sub);
  text-align: right;
  user-select: none;
  white-space: nowrap;
}

.sign {
  width: 1%;
  user-select: none;
}

.text {
  white-space: pre-wrap;
  overflow-wrap: anywhere;
}

tr.add {
  background: #eef4dc;
}

tr.remove {
  background: #fcebe8;
}
</style>
