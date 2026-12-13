<!-- 위키 편집 이력. 최근 편집부터 보여 주고, 버전마다 바로 앞 버전과 비교할 수 있다. ?section=으로 섹션 하나만 볼 수 있다. -->
<script setup>
import { ArrowLeft } from '@lucide/vue'
import Button from 'primevue/button'
import { useToast } from 'primevue/usetoast'
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import { RouterLink, useRoute } from 'vue-router'

import { fetchWikiRevisions, hideWikiRevision } from '@/api/wiki'
import BaseBadge from '@/components/common/BaseBadge.vue'
import { cursorOf } from '@/utils/cursor'
import { formatDateTime, formatRelative } from '@/utils/date'
import { compareLocation, replaceRevision, revisionEditorName } from '@/utils/wiki'

const route = useRoute()
const toast = useToast()
// 숨기는 중인 버전 id (같은 버튼을 두 번 누르지 않게)
const hidingId = ref(null)

const revisions = ref([])
const nextCursor = ref(null)
const isLoading = ref(false)
const isLoadingMore = ref(false)
const error = ref(null)
const moreError = ref('')

const documentId = computed(() => Number(route.params.id))
const sectionId = computed(() => (route.query.section ? Number(route.query.section) : null))
// 섹션 하나만 볼 때 제목에 섹션 이름을 쓴다 (이력에 섹션의 지금 제목이 같이 온다)
const sectionHeading = computed(() => revisions.value[0]?.sectionHeading ?? '')

let controller = null

async function load() {
  controller?.abort()
  controller = new AbortController()
  isLoading.value = true
  error.value = null
  moreError.value = ''

  try {
    const page = await fetchWikiRevisions(documentId.value, {
      sectionId: sectionId.value,
      signal: controller.signal,
    })

    revisions.value = page.results
    nextCursor.value = cursorOf(page.next)
  } catch (failure) {
    if (failure.code !== 'REQUEST_CANCELED') {
      error.value = failure
    }
  } finally {
    isLoading.value = false
  }
}

async function loadMore() {
  if (!nextCursor.value || isLoadingMore.value) {
    return
  }

  isLoadingMore.value = true
  moreError.value = ''

  try {
    const page = await fetchWikiRevisions(documentId.value, {
      sectionId: sectionId.value,
      cursor: nextCursor.value,
      signal: controller?.signal,
    })

    revisions.value = [...revisions.value, ...page.results]
    nextCursor.value = cursorOf(page.next)
  } catch (failure) {
    if (failure.code !== 'REQUEST_CANCELED') {
      moreError.value = failure.message
    }
  } finally {
    isLoadingMore.value = false
  }
}

async function hide(revision) {
  if (
    hidingId.value !== null ||
    !window.confirm(
      `${revision.sectionHeading} v${revision.version}을 숨길까요? 숨기면 다른 사람은 이 버전의 내용을 볼 수 없어요.`,
    )
  ) {
    return
  }

  hidingId.value = revision.id

  try {
    const hidden = await hideWikiRevision(documentId.value, revision.id)
    revisions.value = replaceRevision(revisions.value, hidden)
    toast.add({ severity: 'success', summary: '버전을 숨겼어요.', life: 3000 })
  } catch (failure) {
    toast.add({ severity: 'error', summary: failure.message, life: 5000 })
  } finally {
    hidingId.value = null
  }
}

// 다른 문서 · 다른 섹션으로 바뀌면 처음부터 다시 불러온다
watch([documentId, sectionId], load, { immediate: true })
onBeforeUnmount(() => controller?.abort())
</script>

<template>
  <div class="history">
    <header class="heading">
      <RouterLink :to="{ name: 'wiki-document', params: { id: documentId } }" class="back">
        <ArrowLeft :size="16" aria-hidden="true" />
        위키로 돌아가기
      </RouterLink>
      <h1>
        편집 이력
        <span v-if="sectionId && sectionHeading" class="sub">· {{ sectionHeading }}</span>
      </h1>
      <RouterLink
        v-if="sectionId"
        :to="{ name: 'wiki-history', params: { id: documentId } }"
        class="all"
      >
        모든 섹션 이력 보기
      </RouterLink>
    </header>

    <div v-if="error" class="message" role="alert">
      <p>{{ error.message }}</p>
      <Button label="다시 시도" size="small" @click="load" />
    </div>

    <p v-else-if="isLoading && !revisions.length" class="message">이력을 불러오는 중이에요.</p>

    <p v-else-if="!revisions.length" class="message">아직 편집 이력이 없어요.</p>

    <template v-else>
      <ol class="list" :aria-busy="isLoading">
        <li v-for="revision in revisions" :key="revision.id" class="row">
          <div class="main">
            <p class="title">
              <span class="section">{{ revision.sectionHeading }}</span>
              <span class="version">v{{ revision.version }}</span>
              <BaseBadge v-if="revision.isHidden" variant="neutral">숨긴 버전</BaseBadge>
            </p>
            <!-- 그 뒤에 섹션 제목이 바뀌었으면 그때 제목도 보여 준다 -->
            <p
              v-if="!revision.isHidden && revision.heading !== revision.sectionHeading"
              class="old-heading"
            >
              그때 제목: {{ revision.heading }}
            </p>
            <!-- 숨긴 버전 · 숨긴 섹션은 서버가 요약을 null로 보낸다 -->
            <p class="summary" :class="{ 'is-empty': !revision.summary }">
              <template v-if="revision.summary === null">숨겨서 편집 요약을 볼 수 없어요</template>
              <template v-else>
                {{ revision.summary || (revision.previousId ? '편집 요약 없음' : '처음 만듦') }}
              </template>
            </p>
            <p class="meta">
              <span>{{ revisionEditorName(revision) }}</span>
              <span aria-hidden="true">·</span>
              <time :datetime="revision.createdAt" :title="formatDateTime(revision.createdAt)">
                {{ formatRelative(revision.createdAt) }}
              </time>
            </p>
          </div>

          <div class="actions">
            <RouterLink
              v-if="compareLocation(documentId, revision)"
              :to="compareLocation(documentId, revision)"
              class="action"
            >
              이전과 비교
            </RouterLink>
            <RouterLink
              v-if="!sectionId"
              :to="{
                name: 'wiki-history',
                params: { id: documentId },
                query: { section: revision.sectionId },
              }"
              class="action"
            >
              이 섹션만
            </RouterLink>
            <Button
              v-if="revision.canHide"
              class="hide"
              label="숨기기"
              size="small"
              severity="secondary"
              text
              :loading="hidingId === revision.id"
              :disabled="hidingId !== null && hidingId !== revision.id"
              @click="hide(revision)"
            />
          </div>
        </li>
      </ol>

      <div v-if="nextCursor" class="more">
        <Button
          label="더 보기"
          size="small"
          severity="secondary"
          :loading="isLoadingMore"
          @click="loadMore"
        />
        <p v-if="moreError" class="more-error" role="alert">{{ moreError }}</p>
      </div>
    </template>
  </div>
</template>

<style scoped>
.history {
  display: flex;
  flex-direction: column;
  gap: 16px;
  max-width: 840px;
  font-size: 14px;
  line-height: 20px;
}

.heading {
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  gap: 4px;
}

.back,
.all {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  color: var(--color-text-sub);
  text-decoration: none;
}

.all {
  color: var(--color-primary-strong);
}

h1 {
  margin: 0;
  font-size: 24px;
  line-height: 32px;
}

.sub {
  color: var(--color-text-sub);
  font-weight: 500;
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

.list {
  margin: 0;
  padding: 0;
  list-style: none;
  border: 1px solid var(--color-border);
  border-radius: var(--radius-card);
  background: var(--color-card);
}

.row {
  display: flex;
  justify-content: space-between;
  gap: 16px;
  padding: 14px 16px;
}

.row + .row {
  border-top: 1px solid var(--color-border);
}

.main {
  display: flex;
  flex-direction: column;
  gap: 2px;
  min-width: 0;
}

.main p {
  margin: 0;
}

.title {
  display: flex;
  align-items: center;
  gap: 8px;
  font-weight: 600;
}

.version {
  color: var(--color-text-sub);
  font-family: var(--font-mono);
  font-size: 12px;
  font-weight: 500;
}

.old-heading,
.meta,
.summary.is-empty {
  color: var(--color-text-sub);
  font-size: 13px;
}

.summary {
  overflow-wrap: anywhere;
}

.meta {
  display: flex;
  gap: 4px;
}

.actions {
  display: flex;
  flex-shrink: 0;
  align-items: flex-start;
  gap: 12px;
}

.hide {
  margin-top: -6px;
  padding: 4px 6px;
}

.action {
  color: var(--color-primary-strong);
  font-weight: 600;
  white-space: nowrap;
}

.more {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 4px;
}

.more-error {
  margin: 0;
  color: var(--color-danger);
  font-size: 13px;
}

@media (max-width: 767px) {
  .row {
    flex-direction: column;
    gap: 8px;
  }
}
</style>
