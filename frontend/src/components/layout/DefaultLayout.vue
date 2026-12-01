<!-- 로그인한 뒤의 기본 레이아웃. header와 본문. -->
<script setup>
import AppHeader from '@/components/layout/AppHeader.vue'
</script>

<template>
  <a class="skip-link" href="#content">본문으로 건너뛰기</a>
  <AppHeader />
  <main id="content" class="content" tabindex="-1">
    <slot />
  </main>
</template>

<style scoped>
.skip-link {
  position: absolute;
  top: 8px;
  left: 8px;
  padding: 8px 16px;
  border-radius: var(--radius-control);
  background: var(--color-primary-strong);
  color: var(--color-card);
  transform: translateY(-200%);
}

.skip-link:focus {
  transform: none;
}

.content {
  max-width: 1200px;
  margin: 0 auto;
  padding: 24px 16px;
  outline: none;
}
</style>
