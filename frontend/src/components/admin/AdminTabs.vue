<!-- 관리자 화면 윗줄. 화면 사이를 오가는 탭과 내 역할 배지. 반장 · 피드백 탭은 루트에게만 보인다. -->
<script setup>
import { computed } from 'vue'
import { RouterLink } from 'vue-router'

import BaseBadge from '@/components/common/BaseBadge.vue'
import { useAuthStore } from '@/stores/auth'
import { adminRoleBadge, adminRoleLabel } from '@/utils/adminRole'

const auth = useAuthStore()

const tabs = computed(() => [
  { name: 'admin-signup-requests', label: '가입 승인' },
  { name: 'admin-banned-words', label: '금칙어' },
  { name: 'admin-notices', label: '공지' },
  { name: 'admin-chat-rooms', label: '채팅방' },
  ...(auth.isRoot
    ? [
        { name: 'admin-class-leaders', label: '반장' },
        { name: 'admin-feedback', label: '피드백' },
      ]
    : []),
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

    <BaseBadge v-if="roleLabel" class="role" :variant="adminRoleBadge(auth.user)">
      {{ roleLabel }}
    </BaseBadge>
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
  min-width: 0;
  /* 좁은 화면에서 탭이 많으면 글자를 세로로 꺾지 않고 옆으로 넘긴다 */
  overflow-x: auto;
}

.tab {
  flex: none;
  padding: 8px 0;
  white-space: nowrap;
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

/* 탭이 없으면 배지만 오른쪽에 둔다 */
.role {
  flex: none;
  margin: 6px 0 6px auto;
}

/* 좁은 화면에서는 배지를 윗줄로 올려 탭이 너비를 다 쓰게 한다 */
@media (max-width: 640px) {
  .bar {
    flex-direction: column-reverse;
    align-items: stretch;
    gap: 4px;
  }

  .role {
    margin: 0;
    align-self: flex-start;
  }
}
</style>
