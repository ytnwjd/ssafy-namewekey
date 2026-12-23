<!--
  우리 반 친구들. 직군으로 거르고, 누르면 그 친구 위키로 간다.
  순서는 서버가 정한다: 내 위키가 맨 앞, 나머지는 가나다순. 내 원형은 연한 색으로 구분한다.
-->
<script setup>
import { computed, ref } from 'vue'
import { RouterLink } from 'vue-router'

import BaseCard from '@/components/common/BaseCard.vue'
import WidgetState from '@/components/main/WidgetState.vue'
import { useAuthStore } from '@/stores/auth'
import { ROLE_FILTERS, filterClassmates, primaryRoleName } from '@/utils/main'
import { initialOf } from '@/utils/wiki'

const props = defineProps({
  classmates: { type: Array, default: () => [] },
  isLoading: { type: Boolean, default: false },
  error: { type: String, default: '' },
})

defineEmits(['retry'])

const auth = useAuthStore()
const role = ref('')
const shown = computed(() => filterClassmates(props.classmates, role.value))
</script>

<template>
  <BaseCard as="section" title-tag="h2" class="widget">
    <template #title>
      우리 반 친구들
      <span v-if="classmates.length" class="count">{{ classmates.length }}명</span>
    </template>
    <template #actions>
      <span class="hint">프로필을 누르면 위키로 이동해요</span>
    </template>

    <div role="group" aria-label="직군" class="filters">
      <button
        v-for="item in ROLE_FILTERS"
        :key="item.value"
        type="button"
        class="chip"
        :aria-pressed="role === item.value"
        @click="role = item.value"
      >
        {{ item.label }}
      </button>
    </div>

    <WidgetState
      :is-loading="isLoading"
      :error="error"
      :is-empty="!shown.length"
      :empty-text="
        role ? '이 직군을 희망하는 친구가 아직 없어요.' : '아직 위키가 있는 친구가 없어요.'
      "
      @retry="$emit('retry')"
    >
      <ul class="friends">
        <li v-for="card in shown" :key="card.id">
          <RouterLink :to="{ name: 'wiki-document', params: { id: String(card.id) } }">
            <img
              v-if="card.owner.profileImage"
              :src="card.owner.profileImage"
              alt=""
              class="avatar"
            />
            <span
              v-else
              class="avatar"
              :class="{ 'is-mine': card.owner.id === auth.user?.id }"
              aria-hidden="true"
            >
              {{ initialOf(card.owner.name) }}
            </span>
            <span class="name">{{ card.owner.name }}</span>
            <span class="role">{{ primaryRoleName(card.owner) || '직군 미정' }}</span>
          </RouterLink>
        </li>
      </ul>
    </WidgetState>
  </BaseCard>
</template>

<style scoped>
.count {
  color: var(--color-primary);
}

.hint {
  color: var(--color-text-sub);
  font-size: 12px;
  line-height: 16px;
}

.filters {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}

.chip {
  border: 1px solid var(--color-border);
  border-radius: var(--radius-pill);
  padding: 5px 12px;
  background: var(--color-card);
  color: var(--color-text);
  font: inherit;
  font-size: 12px;
  cursor: pointer;
}

.chip[aria-pressed='true'] {
  border-color: var(--color-primary);
  background: var(--color-primary);
  color: #fff;
  font-weight: 500;
}

.friends {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(84px, 1fr));
  gap: 14px 8px;
  margin: 0;
  padding: 0;
  list-style: none;
}

.friends a {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 4px;
  color: var(--color-text);
  text-decoration: none;
}

.avatar {
  display: flex;
  align-items: center;
  justify-content: center;
  width: 52px;
  height: 52px;
  border-radius: 999px;
  background: var(--color-primary-light);
  color: var(--color-primary);
  font-size: 18px;
  font-weight: 700;
  object-fit: cover;
}

.avatar.is-mine {
  background: var(--color-surface-green);
  color: var(--color-primary);
}

.name {
  max-width: 100%;
  overflow: hidden;
  font-size: 13px;
  line-height: 18px;
  font-weight: 500;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.role {
  color: var(--color-text-sub);
  font-size: 11px;
  line-height: 14px;
}
</style>
