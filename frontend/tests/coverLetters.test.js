import { describe, expect, it } from 'vitest'

import {
  buildPayload,
  buildSavePayload,
  charCountText,
  defaultJobTitle,
  defaultSelection,
  editedCharCount,
  editsFromDraft,
  evidenceText,
  formFromDraft,
  fullAnswerText,
  generateFailureMessage,
  hasChosenMyMaterials,
  hasMyMaterials,
  jobErrors,
  latestRequest,
  MAX_CHAR_LIMIT,
  MIN_CHAR_LIMIT,
  newQuestion,
  parseCharLimit,
  questionErrors,
  remainingCount,
  saveError,
  sectionRows,
} from '@/utils/coverLetters'

const materials = {
  wikiSections: [
    { id: 1, heading: '프로필', parentId: null, isEmpty: false, defaultSelected: true },
    { id: 2, heading: '취준 현황', parentId: null, isEmpty: true, defaultSelected: false },
    { id: 3, heading: '우리반 위키', parentId: 2, isEmpty: false, defaultSelected: true },
    { id: 4, heading: '어록', parentId: null, isEmpty: false, defaultSelected: false },
  ],
  skills: [
    { slug: 'django', name: 'Django', level: 2 },
    { slug: 'python', name: 'Python', level: 1 },
  ],
  companyWikiSections: [
    { id: 10, heading: '기업 개요', parentId: null, isEmpty: false, defaultSelected: true },
    { id: 11, heading: '인재상', parentId: null, isEmpty: true, defaultSelected: false },
  ],
}

const selection = (overrides = {}) => ({
  wikiSectionIds: [1],
  skillSlugs: [],
  companyWikiSectionIds: [10],
  postingSkills: true,
  ...overrides,
})

describe('defaultSelection', () => {
  it('서버가 기본 선택한 섹션과 보유 기술 전부를 고른다', () => {
    expect(defaultSelection(materials)).toEqual({
      wikiSectionIds: [1, 3],
      skillSlugs: ['django', 'python'],
      companyWikiSectionIds: [10],
      postingSkills: true,
    })
  })
})

describe('hasMyMaterials', () => {
  it('내용 있는 위키 섹션이나 기술이 있으면 true', () => {
    expect(hasMyMaterials(materials)).toBe(true)
    expect(hasMyMaterials({ ...materials, wikiSections: [] })).toBe(true)
  })

  it('빈 섹션뿐이고 기술도 없으면 false', () => {
    const empty = { ...materials, wikiSections: [materials.wikiSections[1]], skills: [] }

    expect(hasMyMaterials(empty)).toBe(false)
  })
})

describe('hasChosenMyMaterials', () => {
  it('고른 섹션 중 내용이 있는 것이 있으면 true', () => {
    expect(hasChosenMyMaterials(materials, selection())).toBe(true)
  })

  it('빈 섹션만 골랐으면 false, 기술을 고르면 true', () => {
    expect(hasChosenMyMaterials(materials, selection({ wikiSectionIds: [2] }))).toBe(false)
    expect(
      hasChosenMyMaterials(materials, selection({ wikiSectionIds: [], skillSlugs: ['python'] })),
    ).toBe(true)
  })
})

describe('parseCharLimit', () => {
  it.each([
    ['', null],
    ['  ', null],
    [null, null],
    ['500', 500],
    [' 1000 ', 1000],
    [String(MIN_CHAR_LIMIT), MIN_CHAR_LIMIT],
    [String(MAX_CHAR_LIMIT), MAX_CHAR_LIMIT],
    [String(MIN_CHAR_LIMIT - 1), undefined],
    [String(MAX_CHAR_LIMIT + 1), undefined],
    ['5백', undefined],
    ['500.5', undefined],
    ['-500', undefined],
  ])('%j → %j', (input, expected) => {
    expect(parseCharLimit(input)).toBe(expected)
  })
})

describe('questionErrors', () => {
  it('새 문항은 문항이 비어 있다고 알린다', () => {
    expect(questionErrors(newQuestion())).toEqual({ question: '문항을 입력해 주세요.' })
  })

  it('너무 긴 문항과 잘못된 글자 수', () => {
    expect(questionErrors({ question: '가'.repeat(1001), charLimit: '50' })).toEqual({
      question: '문항은 1000자까지 넣을 수 있어요.',
      charLimit: '100~3000 사이 숫자로 넣거나 비워 두세요.',
    })
  })
})

describe('buildPayload', () => {
  const questions = [
    { question: '  지원 동기  ', charLimit: '500' },
    { question: '포부', charLimit: '' },
  ]

  it('문항을 다듬고 글자 수를 숫자로 바꾼다', () => {
    const { payload } = buildPayload({
      companyId: 7,
      jobPostingId: null,
      job: { title: '  백엔드 개발 ', description: ' 주요 업무 ' },
      questions,
      selection: selection({ skillSlugs: ['django'] }),
    })

    expect(payload).toEqual({
      companyId: 7,
      jobPostingId: null,
      jobTitle: '백엔드 개발',
      jobDescription: '주요 업무',
      questions: [
        { question: '지원 동기', charLimit: 500 },
        { question: '포부', charLimit: null },
      ],
      materials: {
        wikiSectionIds: [1],
        skillSlugs: ['django'],
        companyWikiSectionIds: [10],
        // 공고가 없으면 요구 스킬은 보내지 않는다
        postingSkills: false,
      },
    })
  })

  it('공고를 골랐으면 요구 스킬 선택을 그대로 보낸다', () => {
    const { payload } = buildPayload({
      companyId: 7,
      jobPostingId: 3,
      job: { title: '백엔드', description: '' },
      questions,
      selection: selection(),
    })

    expect(payload.jobPostingId).toBe(3)
    expect(payload.materials.postingSkills).toBe(true)
  })

  it('지원 직무가 비어 있으면 직무 에러를 돌려준다', () => {
    const result = buildPayload({
      companyId: 7,
      jobPostingId: null,
      job: { title: '  ', description: '' },
      questions,
      selection: selection(),
    })

    expect(result.payload).toBeUndefined()
    expect(result.jobErrors).toEqual({ title: '지원 직무를 입력해 주세요.' })
  })

  it('잘못된 문항이 있으면 문항별 에러만 돌려준다', () => {
    const result = buildPayload({
      companyId: 7,
      jobPostingId: null,
      job: { title: '백엔드', description: '' },
      questions: [questions[0], { question: ' ', charLimit: '10' }],
      selection: selection(),
    })

    expect(result.payload).toBeUndefined()
    expect(result.errors).toEqual([
      {},
      { question: '문항을 입력해 주세요.', charLimit: '100~3000 사이 숫자로 넣거나 비워 두세요.' },
    ])
  })
})

describe('charCountText', () => {
  it('제한이 있으면 함께, 없으면 글자 수만', () => {
    expect(charCountText(312, 500)).toBe('312 / 500자')
    expect(charCountText(1200, 1500)).toBe('1,200 / 1,500자')
    expect(charCountText(640, null)).toBe('640자')
  })
})

describe('remainingCount', () => {
  it('남은 횟수는 0 아래로 내려가지 않는다', () => {
    expect(remainingCount({ used: 3, limit: 10 })).toBe(7)
    expect(remainingCount({ used: 12, limit: 10 })).toBe(0)
  })
})

describe('sectionRows', () => {
  it('하위 섹션을 표시하고 상위 섹션 이름을 붙인다', () => {
    const rows = sectionRows(materials.wikiSections)

    expect(rows.map((row) => [row.isChild, row.fullName])).toEqual([
      [false, '프로필'],
      [false, '취준 현황'],
      [true, '취준 현황 > 우리반 위키'],
      [false, '어록'],
    ])
  })
})

describe('evidenceText', () => {
  it.each([
    [
      { type: 'wiki_section', id: 3, label: '취준 현황 > 우리반 위키' },
      '내 위키 · 취준 현황 > 우리반 위키',
    ],
    [{ type: 'company_wiki_section', id: 10, label: '기업 개요' }, '기업 위키 · 기업 개요'],
    [{ type: 'skill', id: 'django', label: 'Django' }, '보유 기술 · Django'],
    [{ type: 'job_posting', id: 1, label: '백엔드 신입' }, '공고 · 백엔드 신입'],
    [{ type: 'unknown', id: 1, label: '그 밖' }, '그 밖'],
  ])('%j', (evidence, expected) => {
    expect(evidenceText(evidence)).toBe(expected)
  })
})

describe('generateFailureMessage', () => {
  it('서버 문구를 쓰고 없으면 기본 문구', () => {
    expect(generateFailureMessage({ message: '하루 10번까지' })).toBe('하루 10번까지')
    expect(generateFailureMessage(null)).toBe('초안을 만들지 못했어요. 잠시 후 다시 시도해 주세요.')
  })
})

describe('fullAnswerText', () => {
  it('소제목이 있으면 "[소제목]" 줄을 앞에 붙인다', () => {
    expect(fullAnswerText({ title: '오차를 절반으로', answer: '본문입니다.' })).toBe(
      '[오차를 절반으로]\n본문입니다.',
    )
  })

  it('소제목이 없으면 본문만', () => {
    expect(fullAnswerText({ title: '', answer: '본문입니다.' })).toBe('본문입니다.')
  })
})

describe('defaultJobTitle', () => {
  it('공고를 골랐으면 공고 제목, 아니면 희망 직군 1지망', () => {
    const data = { desiredRoles: ['데이터', '백엔드'] }
    expect(defaultJobTitle(data, { title: '백엔드 신입' })).toBe('백엔드 신입')
    expect(defaultJobTitle(data, null)).toBe('데이터')
    expect(defaultJobTitle({ desiredRoles: [] }, null)).toBe('')
  })

  it('50자에서 자른다', () => {
    expect(defaultJobTitle({ desiredRoles: [] }, { title: '가'.repeat(60) })).toHaveLength(50)
  })
})

describe('jobErrors', () => {
  it('직무명은 필수, 설명은 2000자까지', () => {
    expect(jobErrors({ title: '백엔드', description: '' })).toEqual({})
    expect(jobErrors({ title: '가'.repeat(51), description: '나'.repeat(2001) })).toEqual({
      title: '지원 직무는 50자까지 넣을 수 있어요.',
      description: '직무 설명은 2000자까지 넣을 수 있어요.',
    })
  })
})

const savedDraft = {
  id: 7,
  title: '네이버 자소서',
  jobPosting: { id: 99, title: '지워진 공고', deadlineAt: null },
  materials: {
    wikiSectionIds: [1, 3, 404],
    skillSlugs: ['django', 'rust'],
    companyWikiSectionIds: [10],
    postingSkills: false,
    jobTitle: '백엔드 개발',
    jobDescription: 'API 개발',
  },
  questions: [
    { id: 1, question: '지원 동기', charLimit: 500, title: '소제목', answer: '답변입니다.' },
    { id: 2, question: '협업 경험', charLimit: null, title: '', answer: '둘째 답변' },
  ],
}

describe('formFromDraft', () => {
  const withoutPostings = { ...materials, jobPostings: [] }

  it('저장한 문항 · 직무 · 재료로 채우고 지금 고를 수 없는 것은 뺀다', () => {
    const form = formFromDraft(savedDraft, withoutPostings)

    expect(form.questions).toEqual([
      { question: '지원 동기', charLimit: '500' },
      { question: '협업 경험', charLimit: '' },
    ])
    expect(form.job).toEqual({ title: '백엔드 개발', description: 'API 개발' })
    expect(form.jobPostingId).toBeNull()
    expect(form.selection.wikiSectionIds).toEqual([1, 3])
    expect(form.selection.skillSlugs).toEqual(['django'])
    expect(form.selection.postingSkills).toBe(false)
  })

  it('지금도 스크랩한 공고면 공고를 고른다', () => {
    const withPosting = { ...materials, jobPostings: [{ id: 99, title: '공고', skills: [] }] }

    expect(formFromDraft(savedDraft, withPosting).jobPostingId).toBe(99)
  })

  it('예전 초안에 재료 값이 없어도 빈 값으로 채운다', () => {
    const form = formFromDraft({ ...savedDraft, materials: {}, jobPosting: null }, withoutPostings)

    expect(form.job).toEqual({ title: '', description: '' })
    expect(form.selection.wikiSectionIds).toEqual([])
    expect(form.selection.postingSkills).toBe(true)
  })
})

describe('buildSavePayload', () => {
  it('바뀐 것이 없으면 null', () => {
    expect(buildSavePayload(savedDraft, editsFromDraft(savedDraft))).toBeNull()
  })

  it('바뀐 제목과 문항 필드만 담는다', () => {
    const edits = editsFromDraft(savedDraft)
    edits.title = ' 최종본 '
    edits.questions[1].answer = '고친 답변입니다.  '
    edits.questions[2].title = '새 소제목'

    expect(buildSavePayload(savedDraft, edits)).toEqual({
      title: '최종본',
      questions: [
        { id: 1, answer: '고친 답변입니다.' },
        { id: 2, title: '새 소제목' },
      ],
    })
  })

  it('저장된 답변 끝에 공백이 있어도 그대로면 바뀐 것으로 보지 않는다', () => {
    const spaced = {
      ...savedDraft,
      questions: [{ ...savedDraft.questions[0], answer: '답변입니다. ' }],
    }

    expect(buildSavePayload(spaced, editsFromDraft(spaced))).toBeNull()
  })

  it('앞뒤 공백만 바뀌면 바뀐 것으로 보지 않는다', () => {
    const edits = editsFromDraft(savedDraft)
    edits.questions[1].answer = '  답변입니다.\n'

    expect(buildSavePayload(savedDraft, edits)).toBeNull()
  })
})

describe('saveError', () => {
  it('제목이 비었거나 길이를 넘으면 알려 준다', () => {
    const edits = editsFromDraft(savedDraft)
    expect(saveError(edits)).toBe('')

    edits.title = '  '
    expect(saveError(edits)).toContain('제목')

    edits.title = '제목'
    edits.questions[1].title = '가'.repeat(31)
    expect(saveError(edits)).toContain('소제목')

    edits.questions[1].title = ''
    edits.questions[1].answer = '가'.repeat(5001)
    expect(saveError(edits)).toContain('답변')
  })
})

describe('editedCharCount', () => {
  it('소제목 줄까지 합쳐 센다', () => {
    expect(editedCharCount({ title: ' 소제목 ', answer: '답변 ' })).toBe('[소제목]\n답변'.length)
    expect(editedCharCount({ title: '', answer: '답변' })).toBe(2)
  })
})

describe('latestRequest', () => {
  it('starts a request that stays current until it is replaced', () => {
    const generation = latestRequest()
    const signal = generation.start()

    expect(generation.isCurrent(signal)).toBe(true)
    expect(signal.aborted).toBe(false)
  })

  it('aborts the old request when a new one starts', () => {
    const generation = latestRequest()
    const first = generation.start()
    const second = generation.start()

    expect(first.aborted).toBe(true)
    expect(generation.isCurrent(first)).toBe(false)
    expect(generation.isCurrent(second)).toBe(true)
  })

  it('ignores a late answer after moving to another company', async () => {
    // 회사 A에서 생성을 누르고, 응답 전에 회사 B로 옮긴 상황
    const generation = latestRequest()
    const screen = { draft: null, used: 0, isGenerating: true }
    let answer
    const pending = new Promise((resolve) => {
      answer = resolve
    })

    const signal = generation.start()
    const run = (async () => {
      try {
        const created = await pending
        if (!generation.isCurrent(signal)) {
          return
        }
        screen.draft = created
        screen.used += 1
      } finally {
        if (generation.isCurrent(signal)) {
          screen.isGenerating = false
        }
      }
    })()

    generation.cancel()
    screen.isGenerating = false
    answer({ id: 1, company: { id: 'A' } })
    await run

    expect(signal.aborted).toBe(true)
    expect(screen).toEqual({ draft: null, used: 0, isGenerating: false })
  })

  it('does not let a late failure from the old company touch the new screen', async () => {
    const generation = latestRequest()
    const signal = generation.start()
    generation.cancel()
    const next = generation.start()

    let message = ''
    try {
      await Promise.reject(new Error('한도'))
    } catch {
      if (generation.isCurrent(signal)) {
        message = '한도'
      }
    }

    expect(message).toBe('')
    expect(generation.isCurrent(next)).toBe(true)
  })

  it('cancel without a request is harmless', () => {
    const generation = latestRequest()

    expect(() => generation.cancel()).not.toThrow()
  })
})
