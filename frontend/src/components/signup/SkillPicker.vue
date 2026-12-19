<!-- 보유 기술 검색 · 추가와 숙련도 선택. -->
<script setup>
import { X } from '@lucide/vue'
import AutoComplete from 'primevue/autocomplete'
import Button from 'primevue/button'
import Select from 'primevue/select'
import { computed, onUnmounted, ref } from 'vue'

import { searchSkills } from '@/api/profiles'
import { MAX_SKILLS, SKILL_LEVELS } from '@/utils/signupForm'

const skills = defineModel({ type: Array, required: true })

defineProps({ error: { type: String, default: '' } })

const query = ref('')
const suggestions = ref([])
const searchError = ref('')

const isFull = computed(() => skills.value.length >= MAX_SKILLS)

let controller = null

async function search({ query: value }) {
  controller?.abort()
  controller = new AbortController()
  searchError.value = ''

  const { signal } = controller

  try {
    const found = await searchSkills(value.trim(), { signal })
    const picked = new Set(skills.value.map((skill) => skill.slug))

    suggestions.value = found.filter((skill) => !picked.has(skill.slug))
  } catch {
    if (signal.aborted) {
      return
    }

    suggestions.value = []
    searchError.value = '기술 목록을 불러오지 못했어요. 잠시 후 다시 검색해 주세요.'
  }
}

function add({ value }) {
  if (!isFull.value && !skills.value.some((skill) => skill.slug === value.slug)) {
    skills.value = [...skills.value, { slug: value.slug, name: value.name, level: 1 }]
  }

  // 고른 뒤에는 다음 검색을 바로 할 수 있게 비운다.
  query.value = ''
}

function setLevel(slug, level) {
  skills.value = skills.value.map((skill) => (skill.slug === slug ? { ...skill, level } : skill))
}

function remove(slug) {
  skills.value = skills.value.filter((skill) => skill.slug !== slug)
}

onUnmounted(() => controller?.abort())
</script>

<template>
  <div class="picker">
    <AutoComplete
      v-model="query"
      input-id="signup-skill"
      :suggestions="suggestions"
      option-label="name"
      placeholder="기술 이름을 검색하세요"
      :min-length="1"
      :disabled="isFull"
      fluid
      :invalid="Boolean(error)"
      @complete="search"
      @option-select="add"
    >
      <template #empty>찾는 기술이 없어요.</template>
    </AutoComplete>

    <ul v-if="skills.length" class="list">
      <li v-for="skill in skills" :key="skill.slug">
        <span class="name">{{ skill.name }}</span>
        <Select
          :model-value="skill.level"
          :options="SKILL_LEVELS"
          option-label="label"
          option-value="value"
          :aria-label="`${skill.name} 숙련도`"
          size="small"
          @update:model-value="setLevel(skill.slug, $event)"
        />
        <Button
          text
          severity="secondary"
          size="small"
          :aria-label="`${skill.name} 빼기`"
          @click="remove(skill.slug)"
        >
          <X :size="16" aria-hidden="true" />
        </Button>
      </li>
    </ul>

    <span v-if="searchError" class="field-error" role="alert">{{ searchError }}</span>
    <span v-else-if="error" class="field-error">{{ error }}</span>
    <span class="hint">
      최대 {{ MAX_SKILLS }}개. 가입한 뒤 마이페이지에서도 추가할 수 있어요.
    </span>
  </div>
</template>

<style scoped>
.picker {
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.list {
  display: flex;
  flex-direction: column;
  gap: 6px;
  margin: 0;
  padding: 0;
  list-style: none;
}

.list li {
  display: grid;
  grid-template-columns: minmax(0, 1fr) 120px auto;
  align-items: center;
  gap: 8px;
}

.name {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.hint {
  color: var(--color-text-sub);
  font-size: 12px;
  line-height: 16px;
  font-weight: 400;
}

.field-error {
  color: var(--color-danger);
  font-size: 12px;
  line-height: 16px;
  font-weight: 400;
}
</style>
