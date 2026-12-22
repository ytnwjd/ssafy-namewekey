<script setup>
import { watch } from 'vue'

import { fetchRecommendedRoles } from '@/api/profiles'
import BaseCard from '@/components/common/BaseCard.vue'
import WidgetState from '@/components/main/WidgetState.vue'
import { useWidgetData } from '@/composables/useWidgetData'

const props = defineProps({ skills: { type: Array, required: true } })
const { data, isLoading, error, reload } = useWidgetData((signal) =>
  fetchRecommendedRoles({ signal }),
)
watch(() => props.skills, reload, { deep: true })
</script>

<template>
  <BaseCard as="section" title="추천 직군" title-tag="h2">
    <WidgetState
      :is-loading="isLoading"
      :error="error"
      :is-empty="!data?.roles?.length"
      :empty-text="
        data?.method === 'empty'
          ? '경험이 있는 기술을 등록하면 직군을 추천해요.'
          : '등록한 기술과 연결된 직군이 아직 없어요.'
      "
      @retry="reload"
    >
      <div v-if="data?.roles?.length" aria-live="polite">
        <strong>{{ data.roles.map((role) => role.name).join(' · ') }}</strong>
        <p>
          {{
            data.method === 'spark_ml'
              ? '채용 공고 분류 모델로 보유 기술에 가까운 직군을 찾았어요.'
              : '기술 사전에서 보유 기술과 많이 연결된 직군 순이에요.'
          }}
        </p>
        <small>반영한 기술 · {{ data.skills.join(', ') }}</small>
      </div>
    </WidgetState>
  </BaseCard>
</template>

<style scoped>
strong {
  font-size: 18px;
}
p {
  margin: 8px 0;
  font-size: 14px;
}
small {
  color: var(--color-text-sub);
}
</style>
