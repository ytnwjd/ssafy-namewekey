<!-- 아직 만들지 않은 메뉴의 자리. 각 기능을 만들 때 라우트의 화면을 바꾼다. -->
<script setup>
import { useRoute } from 'vue-router'

const route = useRoute()
</script>

<template>
  <section class="coming-soon">
    <h1>{{ route.meta.title }}</h1>
    <p>준비 중이에요.</p>
  </section>
</template>

<style scoped>
.coming-soon {
  padding: 48px 0;
  text-align: center;
}

h1 {
  margin: 0 0 8px;
  font-size: 24px;
  line-height: 32px;
  font-weight: 700;
}

p {
  margin: 0;
  color: var(--color-text-sub);
}
</style>
