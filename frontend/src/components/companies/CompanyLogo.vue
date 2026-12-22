<!-- 기업 로고. 로고가 없거나 이미지를 못 불러오면 이름 첫 글자를 보여 준다. 크기 · 모양은 부모가 class로 정한다. -->
<script setup>
import { ref, watch } from 'vue'

import { companyInitial } from '@/utils/companies'

const props = defineProps({
  name: { type: String, required: true },
  /** 로고 주소 (서버 logoImage). 없으면 빈 문자열 */
  src: { type: String, default: '' },
})

const failed = ref(false)

// 다른 기업으로 바뀌면 다시 불러와 본다
watch(
  () => props.src,
  () => {
    failed.value = false
  },
)
</script>

<template>
  <div class="company-logo" :class="{ 'is-image': src && !failed }" aria-hidden="true">
    <img v-if="src && !failed" :src="src" alt="" loading="lazy" @error="failed = true" />
    <span v-else>{{ companyInitial(name) }}</span>
  </div>
</template>

<style scoped>
.company-logo.is-image {
  padding: 4px;
  border: 1px solid var(--color-border);
  background: var(--color-card);
}

.company-logo img {
  width: 100%;
  height: 100%;
  object-fit: contain;
}
</style>
