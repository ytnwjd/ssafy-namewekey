<!-- 반장에게만 보이는 우리 반 관리 화면 버튼. 루트는 헤더의 관리자 링크로 들어간다. -->
<script setup>
import { Settings } from '@lucide/vue'
import Button from 'primevue/button'
import { computed } from 'vue'

import { useAuthStore } from '@/stores/auth'

const auth = useAuthStore()
const isLeader = computed(() => auth.isAdmin && !auth.isRoot)
</script>

<template>
  <Button
    v-if="isLeader"
    as="router-link"
    :to="{ name: 'admin-signup-requests' }"
    label="우리 반 WeKey 관리"
    class="class-admin"
  >
    <template #icon>
      <Settings :size="16" aria-hidden="true" />
    </template>
  </Button>
</template>

<style scoped>
.class-admin,
.class-admin:not(:disabled):hover,
.class-admin:not(:disabled):active {
  border-color: var(--color-highlight);
  background: var(--color-highlight);
  color: var(--color-text);
  text-decoration: none;
}

.class-admin:not(:disabled):hover {
  background: color-mix(in srgb, var(--color-highlight) 88%, var(--color-text));
}
</style>
