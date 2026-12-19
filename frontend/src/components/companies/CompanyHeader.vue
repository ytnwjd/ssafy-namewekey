<!-- 기업 분석 문서 위의 기업 헤더. 로고 · 이름 · 업종 · 다른 이름 · 홈페이지와 마지막 수정 정보를 보여 준다. -->
<script setup>
import { ExternalLink } from '@lucide/vue'
import { computed } from 'vue'

import BaseBadge from '@/components/common/BaseBadge.vue'
import { companyInitial, homepageLabel, homepageLink } from '@/utils/companies'
import { formatDateTime, formatRelative } from '@/utils/date'
import { editorName } from '@/utils/wiki'

const props = defineProps({
  /** 기업 상세 (서버 company) */
  company: { type: Object, required: true },
  /** 마지막 편집 (위키 lastEdit). 없으면 null */
  lastEdit: { type: Object, default: null },
  viewCount: { type: Number, default: 0 },
})

const homepage = computed(() => homepageLink(props.company.homepageUrl))
</script>

<template>
  <header class="company">
    <div class="logo" aria-hidden="true">
      <img v-if="company.logoImage" :src="company.logoImage" alt="" />
      <span v-else>{{ companyInitial(company.name) }}</span>
    </div>

    <div class="info">
      <div class="name-row">
        <h1 class="name">{{ company.name }}</h1>
        <BaseBadge v-if="company.industry" variant="neutral">{{ company.industry }}</BaseBadge>
        <BaseBadge v-if="company.isFeatured" variant="green">주요 기업</BaseBadge>
      </div>

      <p v-if="company.aliases.length" class="aliases">
        <span class="sr-only">다른 이름: </span>{{ company.aliases.join(' · ') }}
      </p>

      <a
        v-if="homepage"
        :href="homepage"
        class="homepage"
        target="_blank"
        rel="noopener noreferrer"
      >
        {{ homepageLabel(homepage) }}
        <ExternalLink :size="13" aria-hidden="true" />
        <span class="sr-only">(새 창)</span>
      </a>

      <p class="meta">
        <template v-if="lastEdit">
          <span>{{ editorName(lastEdit) }}님이</span>
          <time :datetime="lastEdit.editedAt" :title="formatDateTime(lastEdit.editedAt)">
            {{ formatRelative(lastEdit.editedAt) }}
          </time>
          <span>고침</span>
          <span aria-hidden="true">·</span>
        </template>
        <span>조회 {{ viewCount.toLocaleString() }}</span>
      </p>
    </div>
  </header>
</template>

<style scoped>
.company {
  display: flex;
  gap: 20px;
  padding: 24px;
  border: 1px solid var(--color-border);
  border-radius: var(--radius-card);
  background: var(--color-card);
  box-shadow: var(--shadow-card);
}

.logo {
  display: grid;
  flex: none;
  place-items: center;
  width: 72px;
  height: 72px;
  overflow: hidden;
  border-radius: 16px;
  background: var(--color-surface-green);
  color: var(--color-primary-strong);
  font-size: 28px;
  font-weight: 700;
}

.logo img {
  width: 100%;
  height: 100%;
  object-fit: contain;
}

.info {
  display: flex;
  flex: 1;
  flex-direction: column;
  gap: 8px;
  min-width: 0;
}

.name-row {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
}

.name {
  margin: 0;
  font-size: 24px;
  font-weight: 700;
  line-height: 32px;
}

.aliases {
  margin: 0;
  color: var(--color-text-sub);
  font-size: 14px;
}

.homepage {
  display: inline-flex;
  align-items: center;
  align-self: flex-start;
  gap: 4px;
  color: var(--color-primary-strong);
  font-size: 14px;
  text-decoration: none;
}

.homepage:hover {
  text-decoration: underline;
}

.meta {
  display: flex;
  flex-wrap: wrap;
  gap: 4px;
  margin: 0;
  color: var(--color-text-sub);
  font-size: 13px;
}

@media (max-width: 640px) {
  .company {
    flex-direction: column;
    padding: 16px;
  }
}
</style>
