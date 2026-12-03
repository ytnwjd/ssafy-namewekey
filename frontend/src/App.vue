<script setup>
import Toast from 'primevue/toast'
import { computed, watch } from 'vue'
import { RouterView, useRoute } from 'vue-router'

import FeedbackDialog from '@/components/feedback/FeedbackDialog.vue'
import BlankLayout from '@/components/layout/BlankLayout.vue'
import DefaultLayout from '@/components/layout/DefaultLayout.vue'
import { useFeedbackDialog } from '@/composables/useFeedbackDialog'
import { useAuthStore } from '@/stores/auth'
import { pageError } from '@/utils/pageError'
import ErrorView from '@/views/error/ErrorView.vue'

const route = useRoute()
const auth = useAuthStore()
const feedback = useFeedbackDialog()

const layout = computed(() => (route.meta.layout === 'blank' ? BlankLayout : DefaultLayout))

// 로그아웃 뒤 다시 로그인했을 때 예전 창이 열리지 않게 한다
watch(
  () => auth.isApproved,
  (isApproved) => {
    if (!isApproved) {
      feedback.close()
    }
  },
)
</script>

<template>
  <component :is="layout">
    <ErrorView v-if="pageError" v-bind="pageError" />
    <RouterView v-else />
  </component>
  <!-- 승인된 사용자만 보낼 수 있다. 로그아웃하면 열려 있던 창도 닫힌다 -->
  <FeedbackDialog
    v-if="feedback.request.value && auth.isApproved"
    v-bind="feedback.request.value"
    @close="feedback.close"
  />
  <Toast />
</template>
