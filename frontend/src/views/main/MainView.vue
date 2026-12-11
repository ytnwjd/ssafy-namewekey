<!-- 메인 화면 자리. 맨 위에 공지, 위젯은 각 기능에서 채운다. -->
<script setup>
import MainNotice from '@/components/main/MainNotice.vue'
</script>

<template>
  <div class="main">
    <MainNotice />
    <h1>남의 WeKey</h1>
  </div>
</template>

<style scoped>
.main {
  display: flex;
  flex-direction: column;
  gap: 16px;
}
</style>
