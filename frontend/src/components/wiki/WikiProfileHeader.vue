<!-- 개인 위키 위의 프로필 헤더. 이름 · 희망 직군 · 한 줄 소개 · 기술과 마지막 수정 정보를 보여 준다. -->
<script setup>
import { computed } from 'vue'

import BaseBadge from '@/components/common/BaseBadge.vue'
import BaseTag from '@/components/common/BaseTag.vue'
import { formatDateTime, formatRelative } from '@/utils/date'
import { editorName, initialOf, SKILL_LEVEL_LABEL } from '@/utils/wiki'

const props = defineProps({
  /** 문서 주인 (서버 owner) */
  owner: { type: Object, required: true },
  /** 마지막 편집 (서버 lastEdit). 없으면 null */
  lastEdit: { type: Object, default: null },
  viewCount: { type: Number, default: 0 },
})

const hasSkills = computed(() => props.owner.skills.length > 0)
</script>

<template>
  <header class="profile">
    <div class="avatar" aria-hidden="true">
      <img v-if="owner.profileImage" :src="owner.profileImage" alt="" />
      <span v-else>{{ initialOf(owner.name) }}</span>
    </div>

    <div class="info">
      <div class="name-row">
        <h1 class="name">{{ owner.name }}</h1>
        <BaseBadge v-for="role in owner.desiredRoles" :key="role.slug" variant="green">
          {{ role.name }}
        </BaseBadge>
      </div>

      <p class="headline" :class="{ 'is-empty': !owner.headline }">
        {{ owner.headline || '한 줄 소개가 아직 없어요.' }}
      </p>

      <ul v-if="hasSkills" class="skills" aria-label="보유 기술">
        <li v-for="skill in owner.skills" :key="skill.slug">
          <BaseTag
            :label="skill.name"
            code
            :title="`${skill.name} · ${SKILL_LEVEL_LABEL[skill.level] ?? ''}`"
          />
        </li>
      </ul>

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
.profile {
  display: flex;
  gap: 20px;
  padding: 24px;
  border: 1px solid var(--color-border);
  border-radius: var(--radius-card);
  background: var(--color-card);
  box-shadow: var(--shadow-card);
}

.avatar {
  display: grid;
  flex: none;
  place-items: center;
  width: 72px;
  height: 72px;
  overflow: hidden;
  border-radius: 50%;
  background: var(--color-surface-green);
  color: var(--color-primary-strong);
  font-size: 28px;
  font-weight: 700;
}

.avatar img {
  width: 100%;
  height: 100%;
  object-fit: cover;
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

.headline {
  margin: 0;
  color: var(--color-text);
}

.headline.is-empty {
  color: var(--color-text-sub);
}

.skills {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  margin: 0;
  padding: 0;
  list-style: none;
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
  .profile {
    flex-direction: column;
    padding: 16px;
  }
}
</style>
