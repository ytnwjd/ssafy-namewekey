import { describe, expect, it } from 'vitest'

import { diffStats, lineDiff } from '@/utils/diff'
import {
  compareLocation,
  handOffWiki,
  revisionEditorName,
  revisionHeading,
  takeHandedOffWiki,
} from '@/utils/wiki'

const shape = (lines) => lines.map((line) => `${line.type[0]} ${line.text}`)

describe('줄 단위 diff', () => {
  it('같은 글은 모두 same', () => {
    expect(shape(lineDiff('a\nb', 'a\nb'))).toEqual(['s a', 's b'])
  })

  it('가운데 줄을 바꾸면 지운 줄 다음에 더한 줄', () => {
    const lines = lineDiff('a\nb\nc', 'a\nB\nc')

    expect(shape(lines)).toEqual(['s a', 'r b', 'a B', 's c'])
    expect(lines.map((line) => [line.oldLine, line.newLine])).toEqual([
      [1, 1],
      [2, null],
      [null, 2],
      [3, 3],
    ])
  })

  it('끼워 넣은 줄과 지운 줄을 찾는다', () => {
    expect(shape(lineDiff('a\nb\nc\nd', 'a\nx\nb\nd'))).toEqual(['s a', 'a x', 's b', 'r c', 's d'])
  })

  it('빈 글과 비교하면 모두 더하거나 지운다', () => {
    expect(shape(lineDiff('', 'a\nb'))).toEqual(['a a', 'a b'])
    expect(shape(lineDiff('a', null))).toEqual(['r a'])
    expect(lineDiff('', '')).toEqual([])
  })

  it('CRLF도 줄로 나눈다', () => {
    expect(shape(lineDiff('a\r\nb', 'a\nb'))).toEqual(['s a', 's b'])
  })

  it('더한 줄 · 지운 줄 수를 센다', () => {
    expect(diffStats(lineDiff('a\nb\nc', 'a\nB\nc\nd'))).toEqual({ added: 2, removed: 1 })
  })

  it('아주 긴 글도 멈추지 않고 결과를 낸다', () => {
    const before = Array.from({ length: 3000 }, (_, i) => `old ${i}`).join('\n')
    const after = Array.from({ length: 3000 }, (_, i) => `new ${i}`).join('\n')

    expect(diffStats(lineDiff(before, after))).toEqual({ added: 3000, removed: 3000 })
  })
})

describe('편집 이력', () => {
  const revision = { id: 9, previousId: 4, heading: 'TMI', isHidden: false, editor: null }

  it('이전 버전이 있으면 비교 화면으로', () => {
    expect(compareLocation(3, revision)).toEqual({
      name: 'wiki-compare',
      params: { id: 3 },
      query: { from: 4, to: 9 },
    })
    expect(compareLocation(3, { ...revision, previousId: null })).toBeNull()
  })

  it('탈퇴한 편집자 표시', () => {
    expect(revisionEditorName(revision)).toBe('탈퇴한 사용자')
    expect(revisionEditorName({ editor: { name: '친구' } })).toBe('친구')
  })

  it('시드 기업 위키의 첫 버전은 서비스 이름으로', () => {
    const seed = { editor: null, version: 1, summary: '기업 위키 생성' }

    expect(revisionEditorName(seed)).toBe('남의 WeKey')
    // 같은 요약이어도 두 번째 버전부터는 사람이 고친 것
    expect(revisionEditorName({ ...seed, version: 2 })).toBe('탈퇴한 사용자')
  })

  it('숨긴 버전 표시', () => {
    expect(revisionHeading({ ...revision, isHidden: true, heading: null })).toBe('숨긴 버전')
    expect(revisionHeading(revision)).toBe('TMI')
  })
})

describe('cursor', () => {
  it('next 주소에서 cursor만 꺼낸다', async () => {
    const { cursorOf } = await import('@/utils/cursor')

    expect(cursorOf('/api/v1/wiki-documents/1/revisions/?cursor=cD0x%3D&section_id=2')).toBe(
      'cD0x=',
    )
    expect(cursorOf(null)).toBeNull()
  })
})

describe('기업 상세로 넘겨주는 위키 문서', () => {
  const wiki = { id: 20, docType: 'company' }

  it('같은 문서를 한 번만 꺼낸다', () => {
    handOffWiki(wiki, 1000)

    expect(takeHandedOffWiki('20', 2000)).toBe(wiki)
    expect(takeHandedOffWiki(20, 2000)).toBeNull()
  })

  it('다른 문서이거나 오래되면 꺼내지 않는다', () => {
    handOffWiki(wiki, 1000)
    expect(takeHandedOffWiki(21, 2000)).toBeNull()

    handOffWiki(wiki, 1000)
    expect(takeHandedOffWiki(20, 1000 + 10_001)).toBeNull()
  })
})
