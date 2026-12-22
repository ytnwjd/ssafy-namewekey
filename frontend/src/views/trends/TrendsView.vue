<script setup>
import GithubActivity from '@/components/trends/GithubActivity.vue'
import BlueskyActivity from '@/components/trends/BlueskyActivity.vue'
import SkillComparison from '@/components/trends/SkillComparison.vue'
</script>

<template>
  <GithubActivity>
    <template #bluesky>
      <BlueskyActivity />
    </template>
    <template #comparison>
      <SkillComparison />
    </template>
  </GithubActivity>
</template>
