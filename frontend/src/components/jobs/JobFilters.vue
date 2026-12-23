<script setup>
import { ref, watch } from 'vue'
import { Search, RotateCcw } from '@lucide/vue'
import Button from 'primevue/button'
import InputText from 'primevue/inputtext'
import Select from 'primevue/select'
import { CAREER_OPTIONS, CLOSED_OPTIONS, DEFAULT_JOB_FILTERS, ORDERING_OPTIONS } from '@/utils/jobs'

const props = defineProps({
  modelValue: {
    type: Object,
    required: true,
  },
  jobRoles: {
    type: Array,
    default: () => [],
  },
  isRecommended: {
    type: Boolean,
    default: false,
  },
})

const emit = defineEmits(['apply'])

const defaultFilters = DEFAULT_JOB_FILTERS

const draft = ref({ ...defaultFilters, ...props.modelValue })

watch(
  () => props.modelValue,
  (value) => {
    draft.value = { ...defaultFilters, ...value }
  },
  { deep: true },
)

function applyFilters() {
  const values = {
    ...draft.value,
    isClosed: props.isRecommended ? props.modelValue.isClosed : draft.value.isClosed,
    ordering: props.isRecommended ? props.modelValue.ordering : draft.value.ordering,
    q: draft.value.q.trim(),
    location: draft.value.location.trim(),
    skills: draft.value.skills
      .split(',')
      .map((skill) => skill.trim())
      .filter(Boolean)
      .join(','),
  }

  draft.value = { ...values }
  emit('apply', values)
}

function resetFilters() {
  draft.value = { ...defaultFilters }
  applyFilters()
}
</script>

<template>
  <form class="job-filters" @submit.prevent="applyFilters">
    <div class="search-row">
      <InputText
        v-model="draft.q"
        placeholder="기업명 또는 채용 공고 검색"
        aria-label="채용 공고 검색"
        class="search-input"
      />

      <Button type="submit" label="검색">
        <template #icon>
          <Search :size="16" />
        </template>
      </Button>
    </div>

    <div class="filter-grid">
      <Select
        v-model="draft.jobRole"
        :options="[{ slug: '', name: '전체 직무' }, ...jobRoles]"
        option-label="name"
        option-value="slug"
        aria-label="직무"
      />

      <Select
        :model-value="draft.careerType || null"
        :options="CAREER_OPTIONS.filter((option) => option.value !== '')"
        placeholder="경력 선택"
        show-clear
        @update:model-value="draft.careerType = $event ?? ''"
        option-label="label"
        option-value="value"
        aria-label="경력"
      />

      <InputText v-model="draft.location" placeholder="근무 지역" aria-label="근무 지역" />

      <InputText
        v-model="draft.skills"
        placeholder="기술 스택 입력 (예: Python, Kafka)"
        aria-label="기술 스택"
      />

      <Select
        v-if="!isRecommended"
        v-model="draft.isClosed"
        :options="CLOSED_OPTIONS"
        option-label="label"
        option-value="value"
        aria-label="채용 상태"
      />

      <Select
        v-if="!isRecommended"
        v-model="draft.ordering"
        :options="ORDERING_OPTIONS"
        option-label="label"
        option-value="value"
        aria-label="정렬 기준"
      />
    </div>

    <div class="filter-actions">
      <Button type="button" label="초기화" severity="secondary" text @click="resetFilters">
        <template #icon>
          <RotateCcw :size="16" />
        </template>
      </Button>

      <Button type="submit" label="필터 적용" outlined />
    </div>
  </form>
</template>

<style scoped>
.job-filters {
  display: flex;
  flex-direction: column;
  gap: 16px;
  padding: 16px;
  border: 1px solid var(--color-border);
  border-radius: var(--radius-card);
  background: var(--color-card);
}

.search-row {
  display: flex;
  gap: 8px;
}

.search-input {
  flex: 1;
  min-width: 0;
}

.filter-grid {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 8px;
}

.filter-grid > * {
  width: 100%;
  min-width: 0;
}

.filter-actions {
  display: flex;
  justify-content: flex-end;
  gap: 8px;
}

@media (max-width: 768px) {
  .filter-grid {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
}

@media (max-width: 480px) {
  .filter-grid {
    grid-template-columns: 1fr;
  }
}
</style>
