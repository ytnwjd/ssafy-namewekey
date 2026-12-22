/** AI 자소서 화면에서 쓰는 계산. 서버 규칙(serializers.py)과 맞춘다. */

export const MAX_QUESTIONS = 5
export const MAX_QUESTION_CHARS = 1000
export const MIN_CHAR_LIMIT = 100
export const MAX_CHAR_LIMIT = 3000
export const MAX_JOB_TITLE_CHARS = 50
export const MAX_JOB_DESCRIPTION_CHARS = 2000

/** 지원 직무 칸의 처음 값: 고른 공고 제목, 없으면 희망 직군 1지망, 그것도 없으면 빈칸. */
export function defaultJobTitle(materials, posting) {
  const title = posting?.title ?? materials?.desiredRoles?.[0] ?? ''
  return title.slice(0, MAX_JOB_TITLE_CHARS)
}

/** 지원 직무 입력의 에러 { title, description }. 없으면 빈 객체. */
export function jobErrors(job) {
  const errors = {}
  const title = job.title.trim()

  if (!title) {
    errors.title = '지원 직무를 입력해 주세요.'
  } else if (title.length > MAX_JOB_TITLE_CHARS) {
    errors.title = `지원 직무는 ${MAX_JOB_TITLE_CHARS}자까지 넣을 수 있어요.`
  }

  if (job.description.trim().length > MAX_JOB_DESCRIPTION_CHARS) {
    errors.description = `직무 설명은 ${MAX_JOB_DESCRIPTION_CHARS}자까지 넣을 수 있어요.`
  }

  return errors
}

/** 새 문항. 글자 수 제한은 자소서에서 흔한 500자로 시작한다. */
export function newQuestion() {
  return { question: '', charLimit: '500' }
}

/** 재료 응답에서 처음 체크할 것들. 서버의 defaultSelected를 따르고 보유 기술은 모두 고른다. */
export function defaultSelection(materials) {
  return {
    wikiSectionIds: materials.wikiSections.filter((s) => s.defaultSelected).map((s) => s.id),
    skillSlugs: materials.skills.map((s) => s.slug),
    companyWikiSectionIds: materials.companyWikiSections
      .filter((s) => s.defaultSelected)
      .map((s) => s.id),
    postingSkills: true,
  }
}

/** 내 위키에 내용이 있는 섹션이나 보유 기술이 하나라도 있는지. 없으면 내 위키 작성으로 안내한다. */
export function hasMyMaterials(materials) {
  return materials.wikiSections.some((s) => !s.isEmpty) || materials.skills.length > 0
}

/** 고른 것 중 실제로 쓸 수 있는 내 재료(내용 있는 섹션 · 기술)가 있는지. */
export function hasChosenMyMaterials(materials, selection) {
  const chosen = new Set(selection.wikiSectionIds)
  const sections = materials.wikiSections.filter((s) => chosen.has(s.id) && !s.isEmpty)
  return sections.length > 0 || selection.skillSlugs.length > 0
}

/** 글자 수 제한 입력값. 비우면 null(제한 없음), 숫자가 아니거나 범위 밖이면 undefined. */
export function parseCharLimit(value) {
  const text = String(value ?? '').trim()

  if (!text) {
    return null
  }

  if (!/^\d+$/.test(text)) {
    return undefined
  }

  const limit = Number(text)
  return limit >= MIN_CHAR_LIMIT && limit <= MAX_CHAR_LIMIT ? limit : undefined
}

/** 문항 하나의 에러 { question, charLimit }. 없으면 빈 객체. */
export function questionErrors(item) {
  const errors = {}
  const text = item.question.trim()

  if (!text) {
    errors.question = '문항을 입력해 주세요.'
  } else if (text.length > MAX_QUESTION_CHARS) {
    errors.question = `문항은 ${MAX_QUESTION_CHARS}자까지 넣을 수 있어요.`
  }

  if (parseCharLimit(item.charLimit) === undefined) {
    errors.charLimit = `${MIN_CHAR_LIMIT}~${MAX_CHAR_LIMIT} 사이 숫자로 넣거나 비워 두세요.`
  }

  return errors
}

/**
 * 생성 요청 본문. 입력이 잘못됐으면 { errors: [문항별 에러], jobErrors }, 아니면 { payload }.
 * 공고를 고르지 않았으면 공고 요구 스킬은 보내지 않는다.
 */
export function buildPayload({ companyId, jobPostingId, job, questions, selection }) {
  const errors = questions.map(questionErrors)
  const jobError = jobErrors(job)

  if (errors.some((error) => Object.keys(error).length) || Object.keys(jobError).length) {
    return { errors, jobErrors: jobError }
  }

  return {
    payload: {
      companyId,
      jobPostingId: jobPostingId ?? null,
      jobTitle: job.title.trim(),
      jobDescription: job.description.trim(),
      questions: questions.map((item) => ({
        question: item.question.trim(),
        charLimit: parseCharLimit(item.charLimit),
      })),
      materials: {
        wikiSectionIds: selection.wikiSectionIds,
        skillSlugs: selection.skillSlugs,
        companyWikiSectionIds: selection.companyWikiSectionIds,
        postingSkills: Boolean(jobPostingId) && selection.postingSkills,
      },
    },
  }
}

/** "312 / 500자" 또는 제한이 없으면 "312자". */
export function charCountText(count, limit) {
  return limit ? `${count.toLocaleString()} / ${limit.toLocaleString()}자` : `${count}자`
}

/** 복사해서 낼 글: "[소제목]" 줄 + 본문. 서버 글자 수(charCount)와 같은 기준이다. */
export function fullAnswerText(question) {
  return question.title ? `[${question.title}]\n${question.answer}` : question.answer
}

/** 오늘 남은 횟수. */
export function remainingCount(usage) {
  return Math.max(0, usage.limit - usage.used)
}

/** 섹션 목록에서 하위 섹션은 들여 쓴다. 상위 섹션 이름을 붙인 접근성 이름도 만든다. */
export function sectionRows(sections) {
  const headings = new Map(sections.map((s) => [s.id, s.heading]))

  return sections.map((section) => ({
    ...section,
    isChild: section.parentId !== null && section.parentId !== undefined,
    fullName: headings.has(section.parentId)
      ? `${headings.get(section.parentId)} > ${section.heading}`
      : section.heading,
  }))
}

const EVIDENCE_KIND = {
  wikiSection: '내 위키',
  companyWikiSection: '기업 위키',
  skill: '보유 기술',
  jobPosting: '공고',
  job: '지원 직무',
}

/** 근거 태그 글자. 예: "내 위키 · 취준 현황 > Django" */
export function evidenceText(evidence) {
  // 서버 type은 snake_case 값(wiki_section)이라 키처럼 camelCase로 바꿔 찾는다
  const kind = EVIDENCE_KIND[evidence.type.replace(/_(\w)/g, (_, c) => c.toUpperCase())]
  return kind ? `${kind} · ${evidence.label}` : evidence.label
}

/** 생성 실패 문구. 서버 문구(한도 · AI 실패 · 입력 오류)를 그대로 쓴다. */
export function generateFailureMessage(error) {
  return error?.message || '초안을 만들지 못했어요. 잠시 후 다시 시도해 주세요.'
}

export const MAX_DRAFT_TITLE_CHARS = 100
export const MAX_TITLE_CHARS = 30
export const MAX_ANSWER_CHARS = 5000

/**
 * 저장한 초안을 다시 열 때 입력 칸을 채운다.
 * 지금은 고를 수 없는 재료(지운 섹션 · 스크랩 취소한 공고 등)는 빼고 채운다.
 */
export function formFromDraft(draft, materials) {
  const saved = draft.materials ?? {}
  const keep = (ids, items, key) => {
    const known = new Set(items.map((item) => item[key]))
    return (ids ?? []).filter((id) => known.has(id))
  }
  const postingId = draft.jobPosting?.id ?? null
  const hasPosting = materials.jobPostings.some((posting) => posting.id === postingId)

  return {
    questions: draft.questions.map((item) => ({
      question: item.question,
      charLimit: item.charLimit ? String(item.charLimit) : '',
    })),
    jobPostingId: hasPosting ? postingId : null,
    job: { title: saved.jobTitle ?? '', description: saved.jobDescription ?? '' },
    selection: {
      wikiSectionIds: keep(saved.wikiSectionIds, materials.wikiSections, 'id'),
      skillSlugs: keep(saved.skillSlugs, materials.skills, 'slug'),
      companyWikiSectionIds: keep(saved.companyWikiSectionIds, materials.companyWikiSections, 'id'),
      postingSkills: saved.postingSkills ?? true,
    },
  }
}

/** 초안 고치기 칸의 처음 값. { title, questions: { [id]: { title, answer } } } */
export function editsFromDraft(draft) {
  return {
    title: draft.title,
    questions: Object.fromEntries(
      draft.questions.map((item) => [item.id, { title: item.title, answer: item.answer }]),
    ),
  }
}

/** 고친 것만 담은 저장 요청 본문. 바뀐 것이 없으면 null. */
export function buildSavePayload(draft, edits) {
  const body = {}
  const title = edits.title.trim()

  if (title !== draft.title.trim()) {
    body.title = title
  }

  const questions = draft.questions
    .map((item) => {
      const edit = edits.questions[item.id]
      const change = { id: item.id }

      // 저장된 값의 앞뒤 공백 차이는 고친 것으로 보지 않는다
      if (edit.title.trim() !== item.title.trim()) {
        change.title = edit.title.trim()
      }

      if (edit.answer.trim() !== item.answer.trim()) {
        change.answer = edit.answer.trim()
      }

      return change
    })
    .filter((change) => Object.keys(change).length > 1)

  if (questions.length) {
    body.questions = questions
  }

  return Object.keys(body).length ? body : null
}

/** 저장 전 입력 확인. 에러 문구 또는 빈 문자열. */
export function saveError(edits) {
  const title = edits.title.trim()

  if (!title) {
    return '초안 제목을 입력해 주세요.'
  }

  if (title.length > MAX_DRAFT_TITLE_CHARS) {
    return `초안 제목은 ${MAX_DRAFT_TITLE_CHARS}자까지 쓸 수 있어요.`
  }

  for (const edit of Object.values(edits.questions)) {
    if (edit.title.trim().length > MAX_TITLE_CHARS) {
      return `소제목은 ${MAX_TITLE_CHARS}자까지 쓸 수 있어요.`
    }

    if (edit.answer.trim().length > MAX_ANSWER_CHARS) {
      return `답변은 ${MAX_ANSWER_CHARS.toLocaleString()}자까지 저장할 수 있어요.`
    }
  }

  return ''
}

/** 고치는 중인 글의 글자 수 (서버 charCount와 같은 기준: "[소제목]" 줄 포함). */
export function editedCharCount(edit) {
  return fullAnswerText({ title: edit.title.trim(), answer: edit.answer.trim() }).length
}

/**
 * 가장 최근에 시작한 요청 하나만 화면에 반영하게 한다.
 * start()는 이전 요청을 취소하고 새 signal을 준다. 다른 기업으로 옮기면 cancel()을 부른다.
 * 응답 · 실패 · finally에서 isCurrent(signal)이 false면 아무것도 바꾸지 않는다.
 */
export function latestRequest() {
  let current = null

  return {
    start() {
      current?.abort()
      current = new AbortController()
      return current.signal
    },
    cancel() {
      current?.abort()
      current = null
    },
    isCurrent(signal) {
      return current?.signal === signal && !signal.aborted
    },
  }
}
