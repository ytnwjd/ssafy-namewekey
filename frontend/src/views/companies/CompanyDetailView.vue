<!-- 기업 분석 문서. 기업 헤더 · AI 자소서 · 최근 뉴스 아래에 기업 위키(목차 · 섹션 · 편집 · 편집 이력)를 보여 준다. -->
<script setup>
import { ArrowLeft, FileText, Sparkles } from '@lucide/vue'
import Button from 'primevue/button'
import { onBeforeUnmount, ref, watch } from 'vue'
import { RouterLink, useRoute } from 'vue-router'

import { fetchCompany } from '@/api/companies'
import { fetchCoverLetterDrafts } from '@/api/coverLetters'
import CompanyHeader from '@/components/companies/CompanyHeader.vue'
import CompanyNewsCard from '@/components/companies/CompanyNewsCard.vue'
import { showPageError } from '@/utils/pageError'
import WikiDocumentView from '@/views/wiki/WikiDocumentView.vue'

const route = useRoute()

const company = ref(null)
const isLoading = ref(false)
const error = ref(null)
// 이 기업으로 저장한 내 자소서 초안 (최근 수정순). "이어 쓰기"는 가장 최근 초안을 연다
const drafts = ref([])
let controller = null

async function load(id) {
  controller?.abort()
  controller = new AbortController()
  const { signal } = controller

  isLoading.value = true
  error.value = null

  try {
    const data = await fetchCompany(id, { signal })
    company.value = data
    loadDrafts(data.id, signal)
  } catch (failure) {
    if (signal.aborted) {
      return
    }

    // 없는 기업 · 숨긴 기업은 404 화면으로 바꾼다
    if (failure.status === 404) {
      showPageError(failure)
      return
    }

    error.value = failure
  } finally {
    if (!signal.aborted) {
      isLoading.value = false
    }
  }
}

async function loadDrafts(id, signal) {
  try {
    drafts.value = (await fetchCoverLetterDrafts({ companyId: id }, { signal })).items
  } catch {
    // 초안 목록이 없어도 기업 위키는 볼 수 있게 조용히 넘어간다
    drafts.value = []
  }
}

watch(
  () => route.params.id,
  (id) => {
    // 다른 기업으로 옮기면 이전 기업의 위키가 잠깐 보이지 않게 비운다
    company.value = null
    drafts.value = []

    if (id) {
      load(id)
    }
  },
  { immediate: true },
)

onBeforeUnmount(() => controller?.abort())
</script>

<template>
  <div class="page">
    <RouterLink :to="{ name: 'companies' }" class="back">
      <ArrowLeft :size="14" aria-hidden="true" />
      기업 목록
    </RouterLink>

    <div v-if="error" class="message" role="alert">
      <p>{{ error.message }}</p>
      <Button label="다시 시도" @click="load(route.params.id)" />
    </div>

    <p v-else-if="!company" class="message" role="status">
      {{ isLoading ? '기업 정보를 불러오는 중이에요.' : '' }}
    </p>

    <WikiDocumentView v-else :key="company.wikiDocumentId" :document-id="company.wikiDocumentId">
      <template #header="{ wiki }">
        <CompanyHeader :company="company" :last-edit="wiki.lastEdit" :view-count="wiki.viewCount" />
        <section class="cover-letter" aria-labelledby="cover-letter-title">
          <div>
            <h2 id="cover-letter-title" class="cover-letter-title">AI로 자소서 쓰기</h2>
            <p class="cover-letter-text">
              이 기업 위키와 내 위키를 바탕으로 자소서 문항별 초안을 써 줘요.
            </p>
          </div>
          <div class="cover-letter-actions">
            <Button
              v-if="drafts.length"
              as="router-link"
              :to="{
                name: 'company-cover-letter',
                params: { id: company.id },
                query: { draft: drafts[0].id },
              }"
              size="small"
              severity="secondary"
              outlined
            >
              <FileText :size="14" aria-hidden="true" />
              이어 쓰기 ({{ drafts.length }})
            </Button>
            <Button
              as="router-link"
              :to="{ name: 'company-cover-letter', params: { id: company.id } }"
              size="small"
            >
              <Sparkles :size="14" aria-hidden="true" />
              자소서 쓰기
            </Button>
          </div>
        </section>
        <CompanyNewsCard :company-id="company.id" />
      </template>
    </WikiDocumentView>
  </div>
</template>

<style scoped>
.page {
  display: flex;
  flex-direction: column;
  gap: 16px;
}

.back {
  display: inline-flex;
  align-items: center;
  align-self: flex-start;
  gap: 4px;
  color: var(--color-text-sub);
  font-size: 13px;
  text-decoration: none;
}

.back:hover {
  color: var(--color-primary-strong);
}

.cover-letter {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 16px 24px;
  border: 1px solid var(--color-border);
  border-radius: var(--radius-card);
  background: var(--color-surface-green);
}

.cover-letter-title {
  margin: 0;
  font-size: 15px;
}

.cover-letter-text {
  margin: 4px 0 0;
  color: var(--color-text-sub);
  font-size: 13px;
}

.cover-letter-actions {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}

.cover-letter :deep(.p-button) {
  gap: 6px;
  text-decoration: none;
}

.message {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 12px;
  margin: 0;
  padding: 48px 0;
  color: var(--color-text-sub);
  text-align: center;
}
</style>
