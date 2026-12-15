<!--
  마이페이지 보유 기술. 검색해서 추가하고, 숙련도를 바꾸고, 뺀다. 바꿀 때마다 바로 저장한다.
  기술을 추가하면 내 위키 취준 현황 아래에 그 기술 이름의 하위 섹션이 생긴다.
-->
<script setup>
import { X } from '@lucide/vue'
import AutoComplete from 'primevue/autocomplete'
import Button from 'primevue/button'
import Select from 'primevue/select'
import { useToast } from 'primevue/usetoast'
import { computed, onUnmounted, ref } from 'vue'
import { RouterLink } from 'vue-router'

import { addMySkill, deleteMySkill, searchSkills, updateMySkill } from '@/api/profiles'
import BaseTag from '@/components/common/BaseTag.vue'
import { skillAddedMessage } from '@/utils/myProfile'
import { MAX_SKILLS, SKILL_LEVELS } from '@/utils/signupForm'

const props = defineProps({
  skills: { type: Array, required: true },
  /** 내 위키 주소 (하위 섹션 안내 링크). 위키가 없으면 null */
  wikiTo: { type: Object, default: null },
})

const emit = defineEmits(['updated'])

const toast = useToast()

const query = ref('')
const suggestions = ref([])
const level = ref(1)
const searchError = ref('')
// 요청 중인 기술 slug ('' = 없음). 한 번에 하나씩 보내 응답 순서가 꼬이지 않게 한다
const busy = ref('')

const isFull = computed(() => props.skills.length >= MAX_SKILLS)

let controller = null

async function search({ query: value }) {
  controller?.abort()
  controller = new AbortController()
  searchError.value = ''

  const { signal } = controller

  try {
    const found = await searchSkills(value.trim(), { signal })
    const mine = new Set(props.skills.map((skill) => skill.slug))

    suggestions.value = found.filter((skill) => !mine.has(skill.slug))
  } catch {
    if (signal.aborted) {
      return
    }
    suggestions.value = []
    searchError.value = '기술 목록을 불러오지 못했어요. 잠시 후 다시 검색해 주세요.'
  }
}

/** message는 문구 또는 응답을 받아 문구를 만드는 함수 */
async function run(slug, request, message) {
  if (busy.value) {
    return
  }

  busy.value = slug

  try {
    const data = await request()
    emit('updated', data)
    toast.add({
      severity: 'success',
      summary: typeof message === 'function' ? message(data) : message,
      life: 3000,
    })
  } catch (failure) {
    toast.add({ severity: 'error', summary: failure.message, life: 5000 })
  } finally {
    busy.value = ''
  }
}

function add({ value }) {
  query.value = ''
  run(
    value.slug,
    () => addMySkill(value.slug, level.value),
    (data) => skillAddedMessage(value.name, data.wikiSectionAdded),
  )
}

function setLevel(skill, next) {
  if (next !== skill.level) {
    run(skill.slug, () => updateMySkill(skill.slug, next), '숙련도를 바꿨어요.')
  }
}

function remove(skill) {
  run(skill.slug, () => deleteMySkill(skill.slug), `${skill.name}을(를) 뺐어요.`)
}

onUnmounted(() => controller?.abort())
</script>

<template>
  <div class="skills-editor">
    <div class="add">
      <AutoComplete
        v-model="query"
        input-id="my-skill"
        :suggestions="suggestions"
        option-label="name"
        :placeholder="isFull ? `최대 ${MAX_SKILLS}개까지 등록했어요` : '추가할 기술을 검색하세요'"
        :min-length="1"
        :disabled="isFull || Boolean(busy)"
        aria-label="추가할 기술 검색"
        fluid
        @complete="search"
        @option-select="add"
      >
        <template #empty>찾는 기술이 없어요.</template>
      </AutoComplete>
      <Select
        v-model="level"
        :options="SKILL_LEVELS"
        option-label="label"
        option-value="value"
        aria-label="추가할 기술 숙련도"
        class="level-select"
      />
    </div>

    <span v-if="searchError" class="field-error" role="alert">{{ searchError }}</span>
    <span class="hint">
      기술을 추가하면
      <RouterLink v-if="wikiTo" :to="wikiTo">내 위키</RouterLink>
      <template v-else>내 위키</template>
      취준 현황 아래에 그 기술 섹션이 생겨요. 기술을 빼도 섹션과 쓴 내용은 남아요.
    </span>

    <ul v-if="skills.length" class="list">
      <li v-for="skill in skills" :key="skill.slug">
        <BaseTag :label="skill.name" code />
        <Select
          :model-value="skill.level"
          :options="SKILL_LEVELS"
          option-label="label"
          option-value="value"
          :aria-label="`${skill.name} 숙련도`"
          size="small"
          :disabled="Boolean(busy)"
          class="level-select"
          @update:model-value="setLevel(skill, $event)"
        />
        <Button
          type="button"
          text
          severity="secondary"
          size="small"
          :aria-label="`${skill.name} 빼기`"
          :loading="busy === skill.slug"
          :disabled="Boolean(busy)"
          @click="remove(skill)"
        >
          <X :size="16" aria-hidden="true" />
        </Button>
      </li>
    </ul>
    <p v-else class="hint">아직 등록한 기술이 없어요.</p>
  </div>
</template>

<style scoped>
.skills-editor {
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.add {
  display: grid;
  grid-template-columns: minmax(0, 1fr) 128px;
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
  grid-template-columns: minmax(0, 1fr) 128px auto;
  align-items: center;
  gap: 8px;
}

.list li > :first-child {
  justify-self: start;
}

.hint {
  margin: 0;
  color: var(--color-text-sub);
  font-size: 12px;
  line-height: 16px;
}

.field-error {
  color: var(--color-danger);
  font-size: 12px;
  line-height: 16px;
}
</style>
