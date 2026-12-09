/** 위키 화면에서 쓰는 계산. */

/** 보유 기술 숙련도. 서버는 경험 없음(0)을 빼고 보낸다. */
export const SKILL_LEVEL_LABEL = { 1: '미숙', 2: '숙련' }

/** 상단 메뉴 "위키"를 누르면 갈 곳. 내 위키가 있으면 그 문서, 없으면(루트 등) 위키 첫 화면. */
export function myWikiLocation(user) {
  const id = user?.wikiDocumentId

  return id ? { name: 'wiki-document', params: { id: String(id) } } : null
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
