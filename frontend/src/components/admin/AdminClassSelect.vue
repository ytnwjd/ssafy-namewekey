<!-- 관리자 화면의 반 선택. 모든 반을 보는 루트에게만 보이고, 반장은 자기 반만 봐서 그리지 않는다. -->
<script setup>
import Select from 'primevue/select'
import { useToast } from 'primevue/usetoast'
import { computed, onMounted, ref } from 'vue'

import { fetchClasses } from '@/api/classes'
import { useAuthStore } from '@/stores/auth'

const classId = defineModel({ type: Number, default: null })

const auth = useAuthStore()
const toast = useToast()

const classes = ref([])

const options = computed(() => [{ id: null, name: '전체 반' }, ...classes.value])

async function loadClasses() {
  try {
    classes.value = await fetchClasses()
  } catch (failure) {
    console.error(failure)
    toast.add({ severity: 'error', summary: '반 목록을 불러오지 못했어요.', life: 5000 })
  }
}

onMounted(() => {
  if (auth.isRoot) {
    loadClasses()
  }
})
</script>

<template>
  <Select
    v-if="auth.isRoot"
    v-model="classId"
    :options="options"
    option-label="name"
    option-value="id"
    placeholder="전체 반"
    aria-label="보는 범위"
  />
</template>
