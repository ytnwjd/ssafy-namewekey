<script setup>
import { Search } from '@lucide/vue'
import Button from 'primevue/button'
import InputText from 'primevue/inputtext'
import { computed, ref, watch } from 'vue'
import { RouterLink, useRoute, useRouter } from 'vue-router'

import logoUrl from '@/assets/images/logo-header.png'
import { useFeedbackDialog } from '@/composables/useFeedbackDialog'
import { useLogout } from '@/composables/useLogout'
import { useAuthStore } from '@/stores/auth'
import { isActiveMenu, MENU_ITEMS } from '@/utils/menu'
import { normalizeKeyword, parseSearchQuery, Q_MAX, toSearchQuery } from '@/utils/search'

const route = useRoute()
const router = useRouter()
const auth = useAuthStore()
const feedback = useFeedbackDialog()
const { isLoggingOut, logout } = useLogout()

const userName = computed(() => auth.user?.name ?? '')
// 성을 뺀 이름의 첫 글자. 한 글자 이름이면 그대로 쓴다.
const userInitial = computed(() => userName.value[1] ?? userName.value[0])

// 통합 검색창. 검색 결과 화면에서는 지금 검색어를 보여 주고, 다른 화면으로 가면 비운다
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

    <form v-if="auth.isApproved" class="search" role="search" @submit.prevent="search">
      <Search :size="16" class="search-icon" aria-hidden="true" />
      <InputText
        v-model="searchText"
        type="search"
        size="small"
        :maxlength="Q_MAX"
        placeholder="위키 · 자료 · 공고 검색"
        aria-label="위키 · 자료 · 공고 통합 검색"
      />
    </form>

    <div v-if="userName" class="user">
      <RouterLink
        v-if="auth.isAdmin"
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

.search {
  position: relative;
  flex: 0 1 220px;
  min-width: 140px;
}

.search :deep(input) {
  width: 100%;
  padding-left: 32px;
}

.search-icon {
  position: absolute;
  z-index: 2;
  top: 50%;
  left: 10px;
  transform: translateY(-50%);
  color: var(--color-text-sub);
  pointer-events: none;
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

/* 메뉴와 검색창이 한 줄에 다 들어가지 않는 너비: 검색창을 돋보기 크기로 줄이고, 누르면 펼친다 */
@media (min-width: 901px) and (max-width: 1320px) {
  .header {
    gap: 24px;
  }

  .menu {
    gap: 20px;
  }

  .search {
    flex: 0 0 36px;
    min-width: 36px;
    height: 32px;
  }

  .search :deep(input) {
    position: absolute;
    top: 50%;
    right: 0;
    width: 36px;
    padding-right: 0;
    color: transparent;
    cursor: pointer;
    transform: translateY(-50%);
    transition: width 0.15s;
  }

  .search :deep(input::placeholder) {
    color: transparent;
  }

  .search:focus-within :deep(input) {
    z-index: 1;
    width: 260px;
    padding-right: 12px;
    color: var(--color-text);
    cursor: text;
  }

  .search:focus-within :deep(input::placeholder) {
    color: var(--color-text-sub);
  }

  /* 펼친 입력칸은 오른쪽 끝에 붙어 왼쪽으로 자라므로 돋보기도 입력칸 왼쪽 끝으로 옮긴다 (36 - 260 + 10) */
  .search:focus-within .search-icon {
    left: -214px;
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

  /* 검색창은 로고 · 사용자 영역 사이에 남기고, 메뉴만 아랫줄로 */
  .search {
    flex: 1 1 160px;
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

  /* 검색창은 한 줄을 다 쓴다 (메뉴 위) */
  .search {
    order: 1;
    flex: 0 0 100%;
  }

  .menu {
    order: 2;
  }
}
</style>
