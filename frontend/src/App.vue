<script setup>
import Toast from 'primevue/toast'
import { computed } from 'vue'
import { RouterView, useRoute } from 'vue-router'

import BlankLayout from '@/components/layout/BlankLayout.vue'
import DefaultLayout from '@/components/layout/DefaultLayout.vue'
import { pageError } from '@/utils/pageError'
import ErrorView from '@/views/error/ErrorView.vue'

const route = useRoute()
const layout = computed(() => (route.meta.layout === 'blank' ? BlankLayout : DefaultLayout))
</script>

<template>
  <component :is="layout">
    <ErrorView v-if="pageError" v-bind="pageError" />
    <RouterView v-else />
  </component>
  <Toast />
</template>
