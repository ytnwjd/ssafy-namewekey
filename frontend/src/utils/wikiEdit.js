/** 위키 섹션 편집 화면에서 쓰는 계산. */

import { sectionAnchor } from '@/utils/wiki'

/** 섹션 편집 화면 주소. */
export function sectionEditLocation(documentId, sectionId) {
  return {
    name: 'wiki-section-edit',
    params: { id: String(documentId), sectionId: String(sectionId) },
  }
}

/** 편집을 마치거나 그만둔 뒤 돌아갈 곳: 문서의 그 섹션 (기업 위키는 기업 상세). */
export function afterEditLocation(wiki, sectionId) {
  const hash = sectionId ? `#${sectionAnchor(sectionId)}` : ''

  if (wiki?.docType === 'company' && wiki.company) {
    return { name: 'company-detail', params: { id: String(wiki.company.id) }, hash }
  }

  return { name: 'wiki-document', params: { id: String(wiki?.id ?? '') }, hash }
}

/** 왼쪽 섹션 목록: 목차 번호 · 제목 · 편집 권한 · 고칠 수 있는지. 하위 섹션은 한 단계 들여 쓴다. */
export function editNav(sections = []) {
  return sections.flatMap((section, index) => {
    const number = `${index + 1}`
    const item = (target, itemNumber, depth) => ({
      id: target.id,
      number: itemNumber,
      heading: target.heading,
      depth,
      editScope: target.editScope,
      canEdit: Boolean(target.canEdit) && !target.isHidden,
    })

    return [
      item(section, number, 0),
      ...(section.children ?? []).map((child, childIndex) =>
        item(child, `${number}.${childIndex + 1}`, 1),
      ),
    ]
  })
}

/** 섹션 목록에서 id로 섹션(상위 · 하위)을 찾는다. */
export function findSectionIn(sections = [], id) {
  for (const section of sections) {
    if (section.id === id) {
      return section
    }

    const child = section.children?.find((item) => item.id === id)

    if (child) {
      return child
    }
  }

  return null
}

const compact = (text = '') => String(text).replace(/\s+/g, '').toLowerCase()

/**
 * 금칙어가 든 줄 번호(1부터). 서버처럼 대소문자와 공백을 무시하고 찾는다.
 * 여러 줄에 걸쳐 쓴 경우는 줄 단위로 찾지 못해 빈 목록이 된다.
 */
export function bannedLines(text, word) {
  const key = compact(word)

  if (!key) {
    return []
  }

  return String(text ?? '')
    .split('\n')
    .flatMap((line, index) => (compact(line).includes(key) ? [index + 1] : []))
}

/** 금칙어 안내 문구 { title, detail }. 본문의 줄 · 섹션 제목 · 편집 요약 중 어디에 있는지 알려 준다. */
export function bannedNotice(word, draft = {}) {
  const lines = bannedLines(draft.body, word)
  const where = lines.length
    ? `${lines.slice(0, 3).join(', ')}번째 줄`
    : compact(draft.heading).includes(compact(word))
      ? '섹션 제목'
      : compact(draft.summary).includes(compact(word))
        ? '편집 요약'
        : '본문'

  return {
    title: '저장할 수 없는 표현이 있어요',
    detail: `${where}의 "${word}"이(가) 금칙어예요. 고친 뒤 다시 저장해 주세요.`,
  }
}

const escapeRegExp = (text) => text.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')
const escapeHtml = (text) =>
  text.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;')

/**
 * 미리보기 HTML에서 금칙어를 <mark class="banned">로 감싼다.
 * 태그 안(속성)은 건드리지 않고 글자 부분만 바꾼다. 글자 사이 공백은 있어도 찾는다.
 */
export function markBanned(html, word) {
  const chars = [...compact(word)]

  if (!chars.length) {
    return html
  }

  const pattern = new RegExp(chars.map((char) => escapeRegExp(escapeHtml(char))).join('\\s*'), 'gi')

  return html
    .split(/(<[^>]*>)/)
    .map((part) =>
      part.startsWith('<') ? part : part.replace(pattern, '<mark class="banned">$&</mark>'),
    )
    .join('')
}

/** 편집 충돌 안내. 최신 섹션을 마지막으로 저장한 사람 이름이 있으면 넣는다. */
export function conflictMessage(latest) {
  const name = latest?.lastEditedBy?.name

  return name
    ? `${name} 님이 방금 이 섹션을 저장했어요. 그대로 저장하면 ${name} 님 수정이 덮어써져요.`
    : '다른 사람이 방금 이 섹션을 저장했어요. 그대로 저장하면 그 수정이 덮어써져요.'
}
