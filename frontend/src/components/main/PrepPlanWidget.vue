<!--
  AI 준비 플랜. 스크랩 공고 하나를 고르면 그 공고의 부족 기술로 학습 순서를 만들고,
  플랜을 마쳤을 때의 예상 매칭률을 보여 준다. 만든 플랜은 내 위키 '취준 현황'에 추가할 수 있다.
  플랜은 저장하지 않고, 이 화면에 있는 동안 공고별로만 기억한다.
-->
<script setup>
import Button from 'primevue/button'
import { computed, reactive, ref, watch } from 'vue'
import { RouterLink } from 'vue-router'

import { fetchJobScraps } from '@/api/jobs'
import { addPrepPlanToWiki, fetchPrepPlanUsage, generatePrepPlan } from '@/api/prepPlan'
import BaseBadge from '@/components/common/BaseBadge.vue'
import BaseCard from '@/components/common/BaseCard.vue'
import WidgetState from '@/components/main/WidgetState.vue'
import { useWidgetData } from '@/composables/useWidgetData'
import { loadPlanJobs, planFailureMessage, totalWeeks, wikiSteps } from '@/utils/prepPlan'

const { data, isLoading, error, reload } = useWidgetData(async (signal) => {
  const [jobs, usage] = await Promise.all([
    loadPlanJobs((page, pageSize) => fetchJobScraps({ page, page_size: pageSize }, { signal })),
    fetchPrepPlanUsage({ signal }),
  ])
  return { jobs, usage }
})

const jobs = computed(() => data.value?.jobs ?? [])
// 오늘 사용량은 data.usage 하나만 본다. 플랜을 만들면 응답의 usage로 그 값을 바꾼다
const usage = computed(() => data.value?.usage ?? null)
const selectedId = ref(null)
// 공고 id → { plan, isGenerating, error, isAdding, addError, wiki }
const states = reactive({})

watch(data, () => {
  if (!jobs.value.some((job) => job.id === selectedId.value)) {
    selectedId.value = jobs.value[0]?.id ?? null
  }
})

const current = computed(() => (selectedId.value ? (states[selectedId.value] ?? {}) : {}))
const plan = computed(() => current.value.plan ?? null)
const usageText = computed(() =>
  usage.value ? `오늘 ${usage.value.used}/${usage.value.limit}회` : '',
)

function stateOf(id) {
  states[id] ??= {}
  return states[id]
}

async function generate() {
  const id = selectedId.value
  const state = stateOf(id)
  state.isGenerating = true
  state.error = ''
  try {
    const result = await generatePrepPlan(id)
    state.plan = result
    state.wiki = null
    state.addError = ''
    data.value = { ...data.value, usage: result.usage }
  } catch (failure) {
    state.error = planFailureMessage(failure)
  } finally {
    state.isGenerating = false
  }
}

async function addToWiki() {
  const id = selectedId.value
  const state = stateOf(id)
  state.isAdding = true
  state.addError = ''
  try {
    state.wiki = await addPrepPlanToWiki(id, wikiSteps(state.plan.steps))
  } catch (failure) {
    state.addError = planFailureMessage(failure, '내 위키에 추가하지 못했어요.')
  } finally {
    state.isAdding = false
  }
}
</script>

<template>
  <BaseCard as="section" title="AI 준비 플랜" title-tag="h2">
    <template #actions>
      <span class="meta"
        >스크랩 공고 기준<template v-if="usageText"> · {{ usageText }}</template></span
      >
    </template>

    <WidgetState
      :is-loading="isLoading"
      :error="error"
      :is-empty="!jobs.length"
      empty-text="공고를 스크랩하면 부족한 기술의 학습 순서를 만들어 드려요."
      @retry="reload"
    >
      <div class="jobs" role="group" aria-label="기준 공고">
        <button
          v-for="job in jobs"
          :key="job.id"
          type="button"
          class="chip"
          :aria-pressed="job.id === selectedId"
          @click="selectedId = job.id"
        >
          {{ job.companyName }} · {{ job.title }}
        </button>
      </div>

      <p v-if="current.isGenerating" class="status" role="status">
        AI가 플랜을 만들고 있어요. 최대 1분쯤 걸려요.
      </p>

      <template v-else-if="plan">
        <ol class="steps">
          <li v-for="(step, index) in plan.steps" :key="step.skill.slug">
            <span class="no num" aria-hidden="true">{{ index + 1 }}</span>
            <span class="text">
              <span class="skill">
                {{ step.skill.name }}
                <BaseBadge :variant="step.skill.required ? 'missing' : 'neutral'">
                  {{ step.skill.required ? '필수' : '우대' }}
                </BaseBadge>
              </span>
              <span class="tasks">{{ step.tasks }}</span>
            </span>
            <span class="weeks num">{{ step.weeks }}주</span>
          </li>
        </ol>
        <p v-if="plan.comment" class="comment">{{ plan.comment }}</p>

        <div class="summary">
          <span>
            {{ totalWeeks(plan.steps) }}주 플랜을 마치면 예상 매칭률
            <b class="num">{{ plan.score.current }}% → {{ plan.score.expected }}%</b>
          </span>
          <RouterLink
            v-if="current.wiki"
            :to="{ name: 'wiki-document', params: { id: String(current.wiki.documentId) } }"
            class="wiki-link"
          >
            내 위키에 추가했어요 · 보러 가기
          </RouterLink>
          <Button
            v-else
            label="내 위키에 추가"
            size="small"
            severity="secondary"
            :loading="current.isAdding"
            @click="addToWiki"
          />
        </div>
        <p v-if="current.addError" class="error" role="alert">{{ current.addError }}</p>
        <Button
          label="다시 만들기"
          size="small"
          severity="secondary"
          text
          class="again"
          @click="generate"
        />
      </template>

      <div v-else class="start">
        <p class="hint">이 공고에서 부족한 기술을 어떤 순서로 공부하면 좋을지 AI가 정리해요.</p>
        <Button label="플랜 만들기" size="small" @click="generate" />
      </div>

      <p v-if="current.error && !current.isGenerating" class="error" role="alert">
        {{ current.error }}
      </p>
    </WidgetState>
  </BaseCard>
</template>

<style scoped>
.meta {
  color: var(--color-text-sub);
  font-size: 12px;
  line-height: 16px;
}

.jobs {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}

.chip {
  max-width: 100%;
  overflow: hidden;
  border: 1px solid var(--color-border);
  border-radius: var(--radius-pill);
  padding: 5px 12px;
  background: var(--color-card);
  color: var(--color-text);
  font: inherit;
  font-size: 12px;
  text-overflow: ellipsis;
  white-space: nowrap;
  cursor: pointer;
}

.chip:hover {
  background: var(--color-surface-green);
}

.chip[aria-pressed='true'] {
  border-color: var(--color-primary-strong);
  background: var(--color-primary-strong);
  color: #fff;
  font-weight: 500;
}

.steps {
  display: flex;
  flex-direction: column;
  gap: 10px;
  margin: 0;
  padding: 0;
  list-style: none;
}

.steps li {
  display: flex;
  align-items: flex-start;
  gap: 12px;
}

.no {
  display: flex;
  flex: none;
  align-items: center;
  justify-content: center;
  width: 24px;
  height: 24px;
  border-radius: var(--radius-pill);
  background: var(--color-surface-green);
  color: var(--color-primary-strong);
  font-size: 12px;
  font-weight: 700;
}

.text {
  display: flex;
  flex: 1;
  flex-direction: column;
  min-width: 0;
}

.skill {
  display: flex;
  align-items: center;
  gap: 6px;
  font-size: 14px;
  line-height: 20px;
  font-weight: 700;
}

.tasks,
.hint,
.status {
  color: var(--color-text-sub);
  font-size: 12px;
  line-height: 18px;
}

.weeks {
  flex: none;
  color: var(--color-text-sub);
  font-size: 12px;
  line-height: 20px;
}

.comment,
.hint,
.status,
.error {
  margin: 0;
}

.comment {
  font-size: 14px;
  line-height: 20px;
}

.summary {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  padding-top: 12px;
  border-top: 1px solid var(--color-border);
  font-size: 13px;
  line-height: 20px;
}

.wiki-link {
  color: var(--color-primary-strong);
  font-size: 12px;
  font-weight: 500;
}

.start {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}

.again {
  align-self: flex-start;
}

.error {
  color: var(--color-danger);
  font-size: 12px;
  line-height: 16px;
}
</style>
