<!-- 기업 분석 문서. 기업 헤더 아래에 기업 위키(목차 · 섹션 · 편집 · 편집 이력)를 그대로 보여 준다. -->
<script setup>
import { ArrowLeft } from '@lucide/vue'
import Button from 'primevue/button'
import { onBeforeUnmount, ref, watch } from 'vue'
import { RouterLink, useRoute } from 'vue-router'

import { fetchCompany } from '@/api/companies'
import CompanyHeader from '@/components/companies/CompanyHeader.vue'
import { showPageError } from '@/utils/pageError'
import WikiDocumentView from '@/views/wiki/WikiDocumentView.vue'

const route = useRoute()

const company = ref(null)
const isLoading = ref(false)
const error = ref(null)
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

watch(
  () => route.params.id,
  (id) => {
    // 다른 기업으로 옮기면 이전 기업의 위키가 잠깐 보이지 않게 비운다
    company.value = null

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
