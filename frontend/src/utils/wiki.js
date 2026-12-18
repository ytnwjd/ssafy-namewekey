/** 위키 화면에서 쓰는 계산. */

/** 보유 기술 숙련도. 서버는 경험 없음(0)을 빼고 보낸다. */
export const SKILL_LEVEL_LABEL = { 1: '미숙', 2: '숙련' }

/** 상단 메뉴 "위키"를 누르면 갈 곳. 내 위키가 있으면 그 문서, 없으면(루트 등) 위키 첫 화면. */
export function myWikiLocation(user) {
  const id = user?.wikiDocumentId

  return id ? { name: 'wiki-document', params: { id: String(id) } } : null
}

// /wiki/:id로 연 기업 위키를 기업 상세로 옮길 때, 이미 받은 문서를 한 번만 넘겨준다.
// 기업 상세가 같은 문서를 다시 받으면 조회수가 두 번 오르기 때문이다.
const HANDOFF_TTL_MS = 10_000
let handedOff = null

/** 받은 위키 문서를 다음 화면에 넘겨 둔다. */
export function handOffWiki(wiki, now = Date.now()) {
  handedOff = { wiki, at: now }
}

/** 넘겨 둔 문서가 이 id이고 막 넘긴 것이면 꺼낸다 (한 번만). 아니면 null. */
export function takeHandedOffWiki(id, now = Date.now()) {
  const entry = handedOff
  handedOff = null

  if (!entry || String(entry.wiki.id) !== String(id) || now - entry.at > HANDOFF_TTL_MS) {
    return null
  }

  return entry.wiki
}

/** 섹션으로 바로 가는 주소 조각. */
export function sectionAnchor(sectionId) {
  return `section-${sectionId}`
}

/** 목차. 상위 섹션 아래에 하위 섹션을 한 단계 들여 쓴다. */
export function buildToc(sections = []) {
  return sections.flatMap((section, index) => {
    const number = `${index + 1}`

    return [
      { id: section.id, number, heading: section.heading, depth: 0 },
      ...(section.children ?? []).map((child, childIndex) => ({
        id: child.id,
        number: `${number}.${childIndex + 1}`,
        heading: child.heading,
        depth: 1,
      })),
    ]
  })
}

/** 마지막으로 고친 사람 이름. 탈퇴했으면 "탈퇴한 사용자". */
export function editorName(lastEdit) {
  if (!lastEdit) {
    return ''
  }

  return lastEdit.editor?.name ?? '탈퇴한 사용자'
}

/** 프로필 사진이 없을 때 쓸 첫 글자. */
export function initialOf(name = '') {
  return name.trim().charAt(0) || '?'
}

/** 개인 위키 주인이 고를 수 있는 편집 권한. 다른 반은 볼 수 없으니 all은 없다. */
export const EDIT_SCOPE_OPTIONS = [
  { value: 'class', label: '같은 반 누구나' },
  { value: 'owner', label: '나만' },
]

/** 편집 권한 이름. */
export const EDIT_SCOPE_LABEL = { owner: '주인만', class: '같은 반', all: '누구나' }

/** 제목 · 본문 길이 제한 (서버와 같음). */
export const HEADING_MAX = 100
export const BODY_MAX = 20000
export const SUMMARY_MAX = 200

/** 편집을 시작할 때의 입력값. */
export function createDraft(section) {
  return {
    heading: section.heading,
    body: section.body ?? '',
    summary: '',
    editScope: section.editScope,
    // 편집을 시작할 때(또는 충돌 뒤 최신으로 맞춘 뒤)의 권한. 내가 권한을 바꿨는지 알 때 쓴다
    baseEditScope: section.editScope,
    version: section.version,
  }
}

/** 저장하지 않은 변경이 있는지. 편집 요약만 쓴 것은 변경으로 보지 않는다. */
export function isDraftDirty(draft, section) {
  return (
    draft.heading.trim() !== section.heading ||
    draft.body !== (section.body ?? '') ||
    draft.editScope !== section.editScope
  )
}

/** 저장 요청 본문. editScope는 주인이 실제로 바꿨을 때만 보낸다. */
export function toSectionPayload(draft, { canChangeScope = false } = {}) {
  const payload = {
    heading: draft.heading.trim(),
    body: draft.body,
    version: draft.version,
    summary: draft.summary.trim(),
  }

  if (canChangeScope && draft.editScope !== draft.baseEditScope) {
    payload.editScope = draft.editScope
  }

  return payload
}

/**
 * 충돌 뒤 "내 내용 유지하기". 제목 · 본문은 내 것을 두고 version은 최신으로 맞춘다.
 * 편집 권한은 내가 바꾼 경우에만 내 것을 두고, 아니면 최신 권한을 따른다.
 */
export function keepMineOver(draft, latest) {
  const changedScope = draft.editScope !== draft.baseEditScope

  return {
    ...draft,
    version: latest.version,
    editScope: changedScope ? draft.editScope : latest.editScope,
    baseEditScope: latest.editScope,
  }
}

/** 제목 입력 오류. 문제없으면 빈 문자열. */
export function headingError(heading) {
  const value = heading.trim()

  if (!value) {
    return '제목을 입력하세요.'
  }

  return value.length > HEADING_MAX ? `제목은 ${HEADING_MAX}자까지 쓸 수 있어요.` : ''
}

/** 섹션 목록에서 같은 id의 섹션을 바꾼다. 서버 응답에는 children이 없어서 하위 섹션 목록은 그대로 남는다. */
export function replaceSection(sections, updated) {
  return sections.map((section) => {
    if (section.id === updated.id) {
      return { ...section, ...updated }
    }

    const children = section.children ?? []
    const hasChild = children.some((child) => child.id === updated.id)

    return hasChild ? { ...section, children: replaceSection(children, updated) } : section
  })
}

/** 구성원 카드에 보여 줄 기술 수. 나머지는 "+n"으로 줄인다. */
export const MEMBER_SKILL_LIMIT = 3

/** 카드에 보여 줄 기술과 남은 개수. */
export function memberSkills(skills = [], limit = MEMBER_SKILL_LIMIT) {
  return { shown: skills.slice(0, limit), rest: Math.max(skills.length - limit, 0) }
}

/** 주소의 ?q=&page=를 목록 조건으로 읽는다. 잘못된 page는 1. */
export function parseMemberQuery(query = {}) {
  // 주소는 사용자가 직접 고칠 수 있어서 이상한 값이 와도 1페이지로 돌린다
  const page = Number.parseInt(query.page, 10)

  return {
    q: typeof query.q === 'string' ? query.q.trim() : '',
    page: Number.isInteger(page) && page > 0 ? page : 1,
  }
}

/** 목록 조건을 주소로. 기본값(빈 검색어 · 1페이지)은 뺀다. */
export function toMemberQuery({ q = '', page = 1 } = {}) {
  const query = {}

  if (q.trim()) {
    query.q = q.trim()
  }
  if (page > 1) {
    query.page = String(page)
  }

  return query
}

/** 시드 기업 위키를 처음 열 때 만든 첫 버전의 요약 (서버 COMPANY_CREATED_SUMMARY와 같음). */
export const COMPANY_CREATED_SUMMARY = '기업 위키 생성'

/**
 * 이력에 보일 편집자 이름. 탈퇴했으면 "탈퇴한 사용자".
 * 시드 기업 위키의 첫 버전은 사람이 쓴 게 아니라서 서비스 이름으로 보여 준다.
 */
export function revisionEditorName(revision) {
  if (revision.editor) {
    return revision.editor.name
  }

  if (revision.version === 1 && revision.summary === COMPANY_CREATED_SUMMARY) {
    return '남의 WeKey'
  }

  return '탈퇴한 사용자'
}

/** 이력 한 줄의 제목. 숨긴 버전은 제목이 없어서 안내 문구. */
export function revisionHeading(revision) {
  return revision.isHidden ? '숨긴 버전' : revision.heading
}

/** 이전 버전과 비교 화면 주소. 첫 버전이면 null. */
export function compareLocation(documentId, revision) {
  if (!revision.previousId) {
    return null
  }

  return {
    name: 'wiki-compare',
    params: { id: documentId },
    query: { from: revision.previousId, to: revision.id },
  }
}

/** 한 상위 섹션 아래 하위 섹션 최대 개수 (서버와 같음). */
export const SUBSECTION_LIMIT = 40

/**
 * 이 섹션 아래에 하위 섹션을 추가할 수 있는지. 누가 · 어느 섹션 아래에 둘 수 있는지는 서버가
 * canAddChild로 알려 준다 (개인 위키는 주인 · 취준 현황, 기업 위키는 누구나 · 기본 섹션).
 */
export function canAddSubsection(section) {
  return (
    Boolean(section.canAddChild) &&
    !section.isHidden &&
    (section.children?.length ?? 0) < SUBSECTION_LIMIT
  )
}

/**
 * 하위 섹션을 지우거나 옮길 수 있는지. canManage는 서버의 canManageSections
 * (개인 위키는 주인, 기업 위키는 루트). 기본 섹션 · 숨긴 섹션은 안 된다.
 */
export function canManageSubsection(section, canManage) {
  return Boolean(canManage) && !section.templateKey && !section.isHidden
}

/** id 목록에서 index번째를 delta만큼 옮긴 새 목록. 끝을 넘으면 null. */
export function moveId(ids, index, delta) {
  const target = index + delta

  if (index < 0 || index >= ids.length || target < 0 || target >= ids.length) {
    return null
  }

  const next = [...ids]
  ;[next[index], next[target]] = [next[target], next[index]]
  return next
}

/** 상위 섹션의 하위 섹션 목록을 바꾼다. */
export function setChildren(sections, parentId, children) {
  return sections.map((section) => (section.id === parentId ? { ...section, children } : section))
}

/** 상위 섹션 맨 뒤에 하위 섹션을 붙인다. */
export function appendChild(sections, parentId, child) {
  return sections.map((section) =>
    section.id === parentId
      ? { ...section, children: [...(section.children ?? []), child] }
      : section,
  )
}

/** 하위 섹션 하나를 뺀다. */
export function removeChild(sections, childId) {
  return sections.map((section) => {
    const children = section.children ?? []

    return children.some((child) => child.id === childId)
      ? { ...section, children: children.filter((child) => child.id !== childId) }
      : section
  })
}

/** 이력 목록에서 같은 id의 버전을 바꾼다. */
export function replaceRevision(revisions, updated) {
  return revisions.map((revision) => (revision.id === updated.id ? updated : revision))
}

/** 같은 화면에서 다른 위키 문서로 가는지 (주소의 문서 id만 비교한다. #섹션 이동은 아니다). */
export function isOtherDocument(to, from) {
  return String(to.params.id) !== String(from.params.id)
}
