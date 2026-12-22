<!-- 통합 검색창. 메인과 검색 결과 화면에 둔다. 검색 결과 화면에서는 지금 검색어를 채워 둔다. -->
<script setup>
import { Search } from '@lucide/vue'
import Button from 'primevue/button'
import InputText from 'primevue/inputtext'
import { ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'

import { normalizeKeyword, parseSearchQuery, Q_MAX, toSearchQuery } from '@/utils/search'

const route = useRoute()
const router = useRouter()

const searchText = ref('')

watch(
  () => (route.name === 'search' ? parseSearchQuery(route.query).q : ''),
  (q) => {
    searchText.value = q
  },
  { immediate: true },
)

/** 검색 결과 화면(전체 탭)으로 간다. 빈 검색어는 무시한다. */
function search() {
  const q = normalizeKeyword(searchText.value)
  if (!q) {
    return
  }
  router.push({ name: 'search', query: toSearchQuery({ q }) })
}
</script>

<template>
  <form class="search" role="search" @submit.prevent="search">
    <div class="field">
      <Search :size="18" class="search-icon" aria-hidden="true" />
      <InputText
        v-model="searchText"
        type="search"
        :maxlength="Q_MAX"
        placeholder="위키 · 자료 · 공고 검색"
        aria-label="위키 · 자료 · 공고 통합 검색"
        fluid
      />
    </div>
    <Button type="submit" label="검색" severity="secondary" variant="outlined" />
  </form>
</template>

<style scoped>
.search {
  display: flex;
  gap: 8px;
}

.field {
  position: relative;
  flex: 1;
  min-width: 0;
}

.field :deep(input) {
  padding-left: 38px;
}

.search-icon {
  position: absolute;
  z-index: 1;
  top: 50%;
  left: 12px;
  transform: translateY(-50%);
  color: var(--color-text-sub);
  pointer-events: none;
}
</style>
