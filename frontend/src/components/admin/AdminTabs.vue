<!-- 관리자 화면 사이를 오가는 탭. 피드백은 루트에게만 보인다. -->
<script setup>
import { computed } from 'vue'
import { RouterLink } from 'vue-router'

import { useAuthStore } from '@/stores/auth'

const auth = useAuthStore()

const tabs = computed(() => [
  { name: 'admin-signup-requests', label: '가입 승인' },
  ...(auth.isRoot ? [{ name: 'admin-feedback', label: '피드백' }] : []),
])
</script>

<template>
  <!-- 탭이 하나뿐이면 오갈 곳이 없어 그리지 않는다 -->
  <nav v-if="tabs.length > 1" class="tabs" aria-label="관리자 메뉴">
    <RouterLink v-for="tab in tabs" :key="tab.name" :to="{ name: tab.name }" class="tab">
      {{ tab.label }}
    </RouterLink>
  </nav>
</template>

<style scoped>
.tabs {
  display: flex;
  gap: 24px;
  border-bottom: 1px solid var(--color-border);
}

.tab {
  padding: 8px 0;
  color: var(--color-text-sub);
  font-size: 14px;
  line-height: 20px;
  text-decoration: none;
}

.tab:hover,
.tab.router-link-exact-active {
  color: var(--color-primary-strong);
}

.tab.router-link-exact-active {
  font-weight: 700;
  box-shadow: inset 0 -2px 0 var(--color-primary-strong);
}

.tab:focus-visible {
  outline: 2px solid var(--color-primary-strong);
  outline-offset: -2px;
}
</style>
