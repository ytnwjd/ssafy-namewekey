<!-- 관리자 화면 윗줄. 화면 사이를 오가는 탭과 내 역할 배지. 피드백 탭은 루트에게만 보인다. -->
<script setup>
import { computed } from 'vue'
import { RouterLink } from 'vue-router'

import { useAuthStore } from '@/stores/auth'
import { adminRoleLabel } from '@/utils/adminRole'

const auth = useAuthStore()

const tabs = computed(() => [
  { name: 'admin-signup-requests', label: '가입 승인' },
  ...(auth.isRoot ? [{ name: 'admin-feedback', label: '피드백' }] : []),
])

const roleLabel = computed(() => adminRoleLabel(auth.user))
</script>

<template>
  <div class="bar">
    <!-- 탭이 하나뿐이면 오갈 곳이 없어 그리지 않는다 -->
    <nav v-if="tabs.length > 1" class="tabs" aria-label="관리자 메뉴">
      <RouterLink v-for="tab in tabs" :key="tab.name" :to="{ name: tab.name }" class="tab">
        {{ tab.label }}
      </RouterLink>
    </nav>

    <span v-if="roleLabel" class="role" :class="{ 'is-root': auth.isRoot }">
      {{ roleLabel }}
    </span>
  </div>
</template>

<style scoped>
.bar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 16px;
  border-bottom: 1px solid var(--color-border);
}

.tabs {
  display: flex;
  gap: 24px;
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

/* 탭이 없으면(반장) 배지만 오른쪽에 둔다 */
.role {
  margin: 6px 0 6px auto;
  padding: 2px 10px;
  border-radius: var(--radius-pill);
  background: var(--color-surface-green);
  color: var(--color-primary-strong);
  font-size: 12px;
  font-weight: 700;
  line-height: 18px;
}

.role.is-root {
  background: var(--color-surface-peach);
  color: var(--color-accent-strong);
}
</style>
