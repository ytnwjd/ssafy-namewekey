<script setup>
import Button from 'primevue/button'
import { computed } from 'vue'
import { RouterLink, useRoute } from 'vue-router'

import logoUrl from '@/assets/images/logo-header.png'
import { useFeedbackDialog } from '@/composables/useFeedbackDialog'
import { useLogout } from '@/composables/useLogout'
import { useAuthStore } from '@/stores/auth'
import { isActiveMenu, MENU_ITEMS } from '@/utils/menu'

const route = useRoute()
const auth = useAuthStore()
const feedback = useFeedbackDialog()
const { isLoggingOut, logout } = useLogout()

const userName = computed(() => auth.user?.name ?? '')
// 성을 뺀 이름의 첫 글자. 한 글자 이름이면 그대로 쓴다.
const userInitial = computed(() => userName.value[1] ?? userName.value[0])
</script>

<template>
  <header class="header">
    <RouterLink to="/" class="brand">
      <!-- 바로 옆에 서비스 이름이 있어 대체 텍스트는 비운다. -->
      <img class="brand-logo" :src="logoUrl" alt="" width="68" height="32" />
      <span>남의 WeKey</span>
    </RouterLink>

    <nav v-if="auth.isApproved" class="menu" aria-label="주 메뉴">
      <RouterLink
        v-for="item in MENU_ITEMS"
        :key="item.path"
        :to="item.path"
        class="menu-item"
        :class="{ 'is-active': isActiveMenu(item.path, route.path) }"
      >
        {{ item.label }}
      </RouterLink>
    </nav>

    <div v-if="userName" class="user">
      <!-- 반장은 메인 화면의 우리 반 WeKey 관리 버튼으로 들어간다 -->
      <RouterLink
        v-if="auth.isRoot"
        :to="{ name: 'admin-signup-requests' }"
        class="menu-item"
        :class="{ 'is-active': isActiveMenu('/admin', route.path) }"
      >
        관리자
      </RouterLink>
      <Button
        v-if="auth.isApproved"
        label="피드백"
        severity="secondary"
        variant="outlined"
        size="small"
        @click="feedback.open({ category: 'idea' })"
      />
      <!-- 승인된 사용자는 이름을 눌러 마이페이지로 간다 -->
      <RouterLink
        v-if="auth.isApproved"
        :to="{ name: 'mypage' }"
        class="profile-link"
        :class="{ 'is-active': isActiveMenu('/mypage', route.path) }"
        aria-label="마이페이지"
      >
        <span class="avatar" aria-hidden="true">
          <img v-if="auth.user.profileImage" :src="auth.user.profileImage" alt="" />
          <template v-else>{{ userInitial }}</template>
        </span>
        <span class="user-name">{{ userName }}</span>
      </RouterLink>
      <template v-else>
        <span class="avatar" aria-hidden="true">{{ userInitial }}</span>
        <span class="user-name">{{ userName }}</span>
      </template>
      <Button
        label="로그아웃"
        severity="secondary"
        variant="text"
        size="small"
        :loading="isLoggingOut"
        @click="logout"
      />
    </div>
  </header>
</template>

<style scoped>
.header {
  display: flex;
  align-items: center;
  gap: 40px;
  min-height: 64px;
  padding: 12px 40px;
  background: var(--color-card);
  border-bottom: 1px solid var(--color-border);
}

.brand {
  display: flex;
  align-items: center;
  gap: 8px;
  color: var(--color-text);
  font-size: 16px;
  line-height: 24px;
  font-weight: 700;
  text-decoration: none;
  white-space: nowrap;
}

.brand-logo {
  display: block;
}

.menu {
  display: flex;
  flex: 1;
  gap: 28px;
  min-width: 0;
}

.menu-item {
  padding: 6px 0;
  color: var(--color-text-sub);
  font-size: 14px;
  line-height: 20px;
  text-decoration: none;
  white-space: nowrap;
}

.menu-item:hover {
  color: var(--color-primary-strong);
}

.menu-item.is-active {
  color: var(--color-primary-strong);
  font-weight: 700;
  box-shadow: inset 0 -2px 0 var(--color-primary-strong);
}

.brand:focus-visible,
.menu-item:focus-visible {
  outline: 2px solid var(--color-primary-strong);
  outline-offset: -2px;
}

.user {
  display: flex;
  min-width: 0;
  margin-left: auto;
  align-items: center;
  gap: 8px;
  font-size: 14px;
  line-height: 20px;
  font-weight: 500;
  white-space: nowrap;
}

.user-name {
  max-width: 120px;
  overflow: hidden;
  text-overflow: ellipsis;
}

.profile-link {
  display: flex;
  min-width: 0;
  align-items: center;
  gap: 8px;
  padding: 2px 6px 2px 2px;
  border-radius: var(--radius-pill);
  color: var(--color-text);
  text-decoration: none;
}

.profile-link:hover,
.profile-link.is-active {
  color: var(--color-primary-strong);
}

.profile-link:focus-visible {
  outline: 2px solid var(--color-primary-strong);
  outline-offset: 2px;
}

.avatar {
  flex: none;
  display: flex;
  align-items: center;
  justify-content: center;
  width: 32px;
  height: 32px;
  border-radius: var(--radius-pill);
  overflow: hidden;
  background: var(--color-surface-green);
  color: var(--color-primary-strong);
}

.avatar img {
  width: 100%;
  height: 100%;
  object-fit: cover;
}
@media (min-width: 901px) and (max-width: 1320px) {
  .header {
    gap: 24px;
  }

  .menu {
    gap: 20px;
  }
}

/* 좁은 화면: 메뉴를 둘째 줄로 내리고 옆으로 넘긴다 */
@media (max-width: 900px) {
  .header {
    flex-wrap: wrap;
    justify-content: space-between;
    gap: 8px 16px;
    padding: 12px 16px;
  }

  .menu {
    order: 1;
    flex: 0 0 100%;
    gap: 20px;
    overflow-x: auto;
  }

  .menu-item {
    padding: 12px 0;
  }
}

/* 휴대폰: 관리자 링크가 있어도 한 줄에 들어가게 한다 */
@media (max-width: 480px) {
  .header {
    gap: 8px;
  }

  .avatar {
    display: none;
  }

  .user-name {
    max-width: 64px;
  }
}
</style>
