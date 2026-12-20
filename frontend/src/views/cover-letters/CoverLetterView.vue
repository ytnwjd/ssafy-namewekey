<!-- AI 자소서. 문항을 넣고 재료(내 위키 · 보유 기술 · 기업 위키 · 지원 공고)를 골라 문항별 초안을 만든다. -->
<script setup>
import { ArrowLeft, Copy, Plus, Sparkles, Trash2 } from '@lucide/vue'
import Button from 'primevue/button'
import Checkbox from 'primevue/checkbox'
import InputText from 'primevue/inputtext'
import Select from 'primevue/select'
import Textarea from 'primevue/textarea'
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import { RouterLink, useRoute } from 'vue-router'

import { fetchCoverLetterMaterials, generateCoverLetter } from '@/api/coverLetters'
import BaseBadge from '@/components/common/BaseBadge.vue'
import BaseCard from '@/components/common/BaseCard.vue'
import BaseTag from '@/components/common/BaseTag.vue'
import { useAuthStore } from '@/stores/auth'
import {
  buildPayload,
  charCountText,
  defaultJobTitle,
  defaultSelection,
  evidenceText,
  fullAnswerText,
  generateFailureMessage,
  hasChosenMyMaterials,
  hasMyMaterials,
  latestRequest,
  MAX_CHAR_LIMIT,
  MAX_JOB_DESCRIPTION_CHARS,
  MAX_JOB_TITLE_CHARS,
  MAX_QUESTIONS,
  MIN_CHAR_LIMIT,
  newQuestion,
  remainingCount,
  sectionRows,
} from '@/utils/coverLetters'
import { formatDate } from '@/utils/date'
import { showPageError } from '@/utils/pageError'
import { myWikiLocation } from '@/utils/wiki'

const route = useRoute()
const auth = useAuthStore()
const myWiki = computed(() => myWikiLocation(auth.user))

const materials = ref(null)
const loadError = ref(null)
const isLoading = ref(false)
let controller = null

const questions = ref([newQuestion()])
const questionErrorList = ref([])
const jobPostingId = ref(null)
const selection = ref(null)
// 지원 직무. 직접 고치기 전에는 공고 제목 · 희망 직군 1지망으로 채운다
const job = ref({ title: '', description: '' })
const jobErrorMap = ref({})
let isJobTitleEdited = false

const isGenerating = ref(false)
const generateError = ref('')
// 생성 요청. 다른 기업으로 옮기면 취소해서 이전 기업의 결과가 새 화면에 섞이지 않게 한다
const generation = latestRequest()
const draft = ref(null)
// 복사한 답변 표시. 예: "12-full", "12-body"
const copiedKey = ref(null)

const companyId = computed(() => Number(route.params.id))
const remaining = computed(() => (materials.value ? remainingCount(materials.value.usage) : 0))
const wikiRows = computed(() => (materials.value ? sectionRows(materials.value.wikiSections) : []))
const companyRows = computed(() =>
  materials.value ? sectionRows(materials.value.companyWikiSections) : [],
)
const postingOptions = computed(() =>
  (materials.value?.jobPostings ?? []).map((posting) => ({
    ...posting,
    label: posting.deadlineAt
      ? `${posting.title} (~${formatDate(posting.deadlineAt)})`
      : `${posting.title}${posting.isAlwaysOpen ? ' (상시)' : ''}`,
  })),
)
const chosenPosting = computed(
  () => postingOptions.value.find((posting) => posting.id === jobPostingId.value) ?? null,
)
const canGenerate = computed(
  () =>
    Boolean(materials.value && selection.value) &&
    !isGenerating.value &&
    remaining.value > 0 &&
    hasChosenMyMaterials(materials.value, selection.value),
)

async function load(id) {
  controller?.abort()
  controller = new AbortController()
  const { signal } = controller

  isLoading.value = true
  loadError.value = null

  try {
    const data = await fetchCoverLetterMaterials(id, { signal })
    materials.value = data
    selection.value = defaultSelection(data)
    jobPostingId.value = null
    isJobTitleEdited = false
    job.value = { title: defaultJobTitle(data, null), description: '' }
  } catch (failure) {
    if (signal.aborted) {
      return
    }

    if (failure.status === 404) {
      showPageError(failure)
      return
    }

    loadError.value = failure
  } finally {
    if (!signal.aborted) {
      isLoading.value = false
    }
  }
}

watch(
  companyId,
  (id) => {
    generation.cancel()
    isGenerating.value = false
    materials.value = null
    draft.value = null
    generateError.value = ''

    if (id) {
      load(id)
    }
  },
  { immediate: true },
)

onBeforeUnmount(() => {
  controller?.abort()
  generation.cancel()
})

watch(jobPostingId, () => {
  if (materials.value && !isJobTitleEdited) {
    job.value.title = defaultJobTitle(materials.value, chosenPosting.value)
  }
})

function addQuestion() {
  if (questions.value.length < MAX_QUESTIONS) {
    questions.value.push(newQuestion())
  }
}

function removeQuestion(index) {
  questions.value.splice(index, 1)
  questionErrorList.value.splice(index, 1)
}

async function generate() {
  if (!canGenerate.value) {
    return
  }

  const { errors, jobErrors, payload } = buildPayload({
    companyId: companyId.value,
    jobPostingId: jobPostingId.value,
    job: job.value,
    questions: questions.value,
    selection: selection.value,
  })
  questionErrorList.value = errors ?? []
  jobErrorMap.value = jobErrors ?? {}

  if (errors) {
    return
  }

  const signal = generation.start()
  isGenerating.value = true
  generateError.value = ''

  try {
    const created = await generateCoverLetter(payload, { signal })
    if (!generation.isCurrent(signal)) {
      return
    }

    draft.value = created
    materials.value.usage.used += 1
  } catch (failure) {
    if (!generation.isCurrent(signal)) {
      return
    }

    generateError.value = generateFailureMessage(failure)

    // 한도에 닿았으면 남은 횟수를 0으로 맞춘다
    if (failure.code === 'COVER_LETTER_LIMIT') {
      materials.value.usage.used = materials.value.usage.limit
    }
  } finally {
    if (generation.isCurrent(signal)) {
      isGenerating.value = false
    }
  }
}

async function copyAnswer(question, withTitle) {
  const key = `${question.id}-${withTitle ? 'full' : 'body'}`
  try {
    await navigator.clipboard.writeText(withTitle ? fullAnswerText(question) : question.answer)
    copiedKey.value = key
  } catch {
    copiedKey.value = null
  }
}
</script>

<template>
  <div class="page">
    <RouterLink :to="{ name: 'company-detail', params: { id: route.params.id } }" class="back">
      <ArrowLeft :size="14" aria-hidden="true" />
      기업 위키
    </RouterLink>

    <div v-if="loadError" class="message" role="alert">
      <p>{{ loadError.message }}</p>
      <Button label="다시 시도" @click="load(companyId)" />
    </div>

    <p v-else-if="!materials" class="message" role="status">
      {{ isLoading ? '재료를 불러오는 중이에요.' : '' }}
    </p>

    <template v-else>
      <header class="head">
        <div>
          <h1 class="title">AI 자소서 · {{ materials.company.name }}</h1>
          <p class="lead">
            내 위키와 기업 위키를 바탕으로 문항별 초안을 써 줘요. 재료에 없는 경험은 쓰지 않아요.
          </p>
        </div>
        <BaseBadge :variant="remaining ? 'green' : 'neutral'">
          오늘 {{ remaining }}번 남음 ({{ materials.usage.limit }}번 중)
        </BaseBadge>
      </header>

      <BaseCard as="section" title="1. 자소서 문항" title-tag="h2">
        <ol class="questions">
          <li v-for="(item, index) in questions" :key="index" class="question">
            <div class="question-head">
              <label :for="`question-${index}`" class="label">문항 {{ index + 1 }}</label>
              <Button
                v-if="questions.length > 1"
                text
                severity="secondary"
                size="small"
                :aria-label="`문항 ${index + 1} 지우기`"
                @click="removeQuestion(index)"
              >
                <Trash2 :size="14" aria-hidden="true" />
              </Button>
            </div>
            <Textarea
              :id="`question-${index}`"
              v-model="item.question"
              rows="2"
              auto-resize
              placeholder="예: 지원 동기와 입사 후 이루고 싶은 목표를 적어 주세요."
              :invalid="Boolean(questionErrorList[index]?.question)"
            />
            <p v-if="questionErrorList[index]?.question" class="error">
              {{ questionErrorList[index].question }}
            </p>
            <div class="limit">
              <label :for="`limit-${index}`">글자 수 제한</label>
              <InputText
                :id="`limit-${index}`"
                v-model="item.charLimit"
                inputmode="numeric"
                class="limit-input"
                :placeholder="`${MIN_CHAR_LIMIT}~${MAX_CHAR_LIMIT}`"
                :invalid="Boolean(questionErrorList[index]?.charLimit)"
              />
              <span class="hint">자 (공백 포함, 비우면 제한 없음)</span>
            </div>
            <p v-if="questionErrorList[index]?.charLimit" class="error">
              {{ questionErrorList[index].charLimit }}
            </p>
          </li>
        </ol>
        <Button
          v-if="questions.length < MAX_QUESTIONS"
          severity="secondary"
          outlined
          size="small"
          class="add"
          @click="addQuestion"
        >
          <Plus :size="14" aria-hidden="true" />
          문항 추가 ({{ questions.length }}/{{ MAX_QUESTIONS }})
        </Button>
      </BaseCard>

      <BaseCard as="section" title="2. 지원 직무 · 공고" title-tag="h2">
        <template v-if="postingOptions.length">
          <Select
            v-model="jobPostingId"
            :options="postingOptions"
            option-label="label"
            option-value="id"
            placeholder="공고 없이 쓰기"
            show-clear
            aria-label="지원 공고"
            class="posting"
          />
          <label v-if="chosenPosting?.skills.length" class="check">
            <Checkbox v-model="selection.postingSkills" binary input-id="posting-skills" />
            <span>
              공고 요구 스킬 반영 ({{ chosenPosting.skills.map((s) => s.name).join(', ') }})
            </span>
          </label>
        </template>
        <p v-else class="hint">
          이 기업 공고를 스크랩하면 골라서 공고 내용까지 반영할 수 있어요.
          <RouterLink :to="{ name: 'jobs' }">채용 공고 보기</RouterLink>
        </p>

        <div class="job">
          <label for="job-title" class="label">지원 직무 (필수)</label>
          <InputText
            id="job-title"
            v-model="job.title"
            :maxlength="MAX_JOB_TITLE_CHARS"
            placeholder="예: IT 시스템 운영 및 개발"
            :invalid="Boolean(jobErrorMap.title)"
            @input="isJobTitleEdited = true"
          />
          <p v-if="jobErrorMap.title" class="error">{{ jobErrorMap.title }}</p>

          <label for="job-description" class="label">직무 설명 (선택)</label>
          <Textarea
            id="job-description"
            v-model="job.description"
            rows="3"
            auto-resize
            :maxlength="MAX_JOB_DESCRIPTION_CHARS"
            placeholder="채용 공고의 주요 업무 · 자격 요건을 붙여 넣으면 직무에 맞춰 써요."
            :invalid="Boolean(jobErrorMap.description)"
          />
          <p v-if="jobErrorMap.description" class="error">{{ jobErrorMap.description }}</p>
        </div>
      </BaseCard>

      <BaseCard as="section" title="3. 재료" title-tag="h2">
        <div v-if="!hasMyMaterials(materials)" class="notice" role="note">
          <p>
            내 위키가 비어 있어요. 취준 현황 아래에 프로젝트 · 경험을 적어 두면 초안 재료로 쓸 수
            있어요.
          </p>
          <Button
            v-if="myWiki"
            as="router-link"
            :to="myWiki"
            label="내 위키 쓰러 가기"
            size="small"
          />
        </div>

        <fieldset class="group">
          <legend class="legend">
            내 위키
            <RouterLink v-if="myWiki" :to="myWiki" class="legend-link">고치기</RouterLink>
          </legend>
          <p v-if="!wikiRows.length" class="hint">내 위키가 없어요.</p>
          <label
            v-for="row in wikiRows"
            :key="row.id"
            class="check"
            :class="{ 'is-child': row.isChild, 'is-empty': row.isEmpty }"
          >
            <Checkbox
              v-model="selection.wikiSectionIds"
              :value="row.id"
              :disabled="row.isEmpty"
              :input-id="`wiki-${row.id}`"
              :aria-label="row.fullName"
            />
            <span>{{ row.heading }}</span>
            <span v-if="row.isEmpty" class="hint">(비어 있음)</span>
            <span
              v-else-if="row.templateKey === 'quotes' || row.templateKey === 'tmi'"
              class="hint"
            >
              (반 친구들이 쓰는 섹션)
            </span>
          </label>
        </fieldset>

        <fieldset v-if="materials.skills.length" class="group">
          <legend class="legend">보유 기술</legend>
          <div class="skills">
            <label v-for="skill in materials.skills" :key="skill.slug" class="check">
              <Checkbox
                v-model="selection.skillSlugs"
                :value="skill.slug"
                :input-id="`skill-${skill.slug}`"
              />
              <span>{{ skill.name }}</span>
            </label>
          </div>
        </fieldset>

        <fieldset class="group">
          <legend class="legend">{{ materials.company.name }} 기업 위키</legend>
          <p v-if="!companyRows.length" class="hint">기업 위키가 없어요.</p>
          <label
            v-for="row in companyRows"
            :key="row.id"
            class="check"
            :class="{ 'is-child': row.isChild, 'is-empty': row.isEmpty }"
          >
            <Checkbox
              v-model="selection.companyWikiSectionIds"
              :value="row.id"
              :disabled="row.isEmpty"
              :input-id="`company-${row.id}`"
              :aria-label="row.fullName"
            />
            <span>{{ row.heading }}</span>
            <span v-if="row.isEmpty" class="hint">(비어 있음)</span>
          </label>
        </fieldset>
      </BaseCard>

      <div class="actions">
        <p v-if="!hasChosenMyMaterials(materials, selection)" class="hint">
          내용이 있는 내 위키 섹션이나 보유 기술을 하나 이상 골라 주세요.
        </p>
        <p v-else-if="!remaining" class="hint">
          오늘 쓸 수 있는 횟수를 다 썼어요. 내일 다시 써 주세요.
        </p>
        <Button :disabled="!canGenerate" :loading="isGenerating" @click="generate">
          <Sparkles :size="16" aria-hidden="true" />
          {{ isGenerating ? '초안을 쓰는 중이에요' : '초안 쓰기' }}
        </Button>
      </div>
      <p v-if="isGenerating" class="hint status" role="status">
        문항 수에 따라 30초 정도 걸릴 수 있어요. 화면을 닫지 말고 기다려 주세요.
      </p>
      <p v-if="generateError" class="error status" role="alert">{{ generateError }}</p>

      <BaseCard v-if="draft" as="section" title="초안" title-tag="h2" class="result">
        <p class="hint">초안은 자동으로 저장돼요. 그대로 내지 말고 내 말투로 다듬어 주세요.</p>
        <article v-for="(item, index) in draft.questions" :key="item.id" class="answer">
          <h3 class="answer-question">{{ index + 1 }}. {{ item.question }}</h3>
          <p v-if="item.title" class="answer-title">[{{ item.title }}]</p>
          <p class="answer-text">{{ item.answer }}</p>
          <div class="answer-foot">
            <span class="count">{{ charCountText(item.charCount, item.charLimit) }}</span>
            <div class="copy-actions">
              <Button
                v-if="item.title"
                text
                size="small"
                severity="secondary"
                @click="copyAnswer(item, false)"
              >
                {{ copiedKey === `${item.id}-body` ? '복사했어요' : '본문만 복사' }}
              </Button>
              <Button text size="small" severity="secondary" @click="copyAnswer(item, true)">
                <Copy :size="14" aria-hidden="true" />
                {{ copiedKey === `${item.id}-full` ? '복사했어요' : '복사' }}
              </Button>
            </div>
          </div>
          <div v-if="item.tips?.length" class="tips">
            <h4 class="tips-title">더 좋아지려면</h4>
            <ul>
              <li v-for="tip in item.tips" :key="tip">{{ tip }}</li>
            </ul>
            <RouterLink v-if="myWiki" :to="myWiki" class="tips-link">내 위키 고치기</RouterLink>
          </div>
          <div v-if="item.evidence.length" class="evidence">
            <span class="hint">사용한 근거</span>
            <BaseTag
              v-for="evidence in item.evidence"
              :key="`${evidence.type}-${evidence.id}`"
              :label="evidenceText(evidence)"
            />
          </div>
        </article>
      </BaseCard>
    </template>
  </div>
</template>

<style scoped>
.page {
  display: flex;
  flex-direction: column;
  gap: 16px;
  max-width: 880px;
  margin: 0 auto;
}

.back {
  display: inline-flex;
  align-items: center;
  align-self: flex-start;
  gap: 4px;
  color: var(--color-text-sub);
  font-size: 13px;
  text-decoration: none;
}

.back:hover {
  color: var(--color-primary-strong);
}

.message {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 12px;
  margin: 0;
  padding: 48px 0;
  color: var(--color-text-sub);
  text-align: center;
}

.head {
  display: flex;
  flex-wrap: wrap;
  align-items: flex-start;
  justify-content: space-between;
  gap: 12px;
}

.title {
  margin: 0;
  font-size: 22px;
}

.lead {
  margin: 6px 0 0;
  color: var(--color-text-sub);
  font-size: 14px;
}

.questions {
  display: flex;
  flex-direction: column;
  gap: 16px;
  margin: 0;
  padding: 0;
  list-style: none;
}

.question {
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.question-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
}

.label {
  font-size: 14px;
  font-weight: 600;
}

.limit {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
  font-size: 13px;
}

.limit-input {
  width: 96px;
}

.add {
  align-self: flex-start;
  gap: 4px;
}

.posting {
  width: 100%;
  max-width: 520px;
}

.group {
  display: flex;
  flex-direction: column;
  gap: 8px;
  margin: 0;
  padding: 0;
  border: 0;
}

.group + .group {
  margin-top: 8px;
}

.legend {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-bottom: 4px;
  padding: 0;
  font-size: 14px;
  font-weight: 600;
}

.legend-link {
  font-size: 12px;
  font-weight: 400;
}

.check {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 14px;
  cursor: pointer;
}

.check.is-child {
  padding-left: 26px;
}

.check.is-empty {
  color: var(--color-text-sub);
  cursor: default;
}

.skills {
  display: flex;
  flex-wrap: wrap;
  gap: 8px 16px;
}

.notice {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  padding: 12px;
  border-radius: var(--radius-card);
  background: var(--color-bg);
  font-size: 14px;
}

.notice p {
  margin: 0;
}

.actions {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: flex-end;
  gap: 12px;
}

.actions :deep(.p-button) {
  gap: 6px;
}

.hint {
  margin: 0;
  color: var(--color-text-sub);
  font-size: 13px;
}

.error {
  margin: 0;
  color: var(--color-danger);
  font-size: 13px;
}

.status {
  text-align: right;
}

.answer {
  display: flex;
  flex-direction: column;
  gap: 8px;
  padding-top: 12px;
  border-top: 1px solid var(--color-border);
}

.answer-question {
  margin: 0;
  font-size: 15px;
}

.job {
  display: flex;
  flex-direction: column;
  gap: 6px;
  margin-top: 12px;
}

.answer-title {
  margin: 0;
  font-size: 14px;
  font-weight: 700;
}

.answer-text {
  margin: 0;
  font-size: 14px;
  line-height: 1.7;
  white-space: pre-wrap;
}

.answer-foot {
  display: flex;
  align-items: center;
  justify-content: space-between;
}

.copy-actions {
  display: flex;
  gap: 4px;
}

.tips {
  padding: 10px 12px;
  border-radius: 8px;
  background: var(--color-surface-green);
  font-size: 13px;
}

.tips-title {
  margin: 0 0 4px;
  font-size: 13px;
}

.tips ul {
  margin: 0 0 6px;
  padding-left: 18px;
  line-height: 1.6;
}

.tips-link {
  font-size: 13px;
}

.count {
  color: var(--color-text-sub);
  font-size: 13px;
}

.evidence {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px;
}
</style>
