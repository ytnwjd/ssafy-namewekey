<script setup>
import GithubActivity from '@/components/main/GithubActivity.vue'
import BlueskyActivity from '@/components/trends/BlueskyActivity.vue'
</script>

<template>
  <GithubActivity>
    <template #bluesky>
      <BlueskyActivity />
    </template>
  </GithubActivity>
</template>
