import { describe, expect, it } from 'vitest'

import { bannedWordScope, canDeleteBannedWord, normalizeBannedWord } from '@/utils/bannedWordAdmin'

const root = { role: 'root', class: null }
const leader = { role: 'leader', class: { id: 1, name: '16기 대전 5반' } }
const globalWord = { id: 1, word: '전체', class: null }
const myWord = { id: 2, word: '우리반', class: { id: 1, name: '16기 대전 5반' } }
const otherWord = { id: 3, word: '다른반', class: { id: 2, name: '다른 반' } }

describe('금칙어 관리', () => {
  it('서버와 같은 규칙으로 정리한다', () => {
    expect(normalizeBannedWord('  Bad   WORD ')).toBe('bad word')
    expect(normalizeBannedWord('   ')).toBe('')
    expect(normalizeBannedWord(null)).toBe('')
  })

  it('반이 없으면 모든 반에 적용된다', () => {
    expect(bannedWordScope(globalWord)).toBe('모든 반')
    expect(bannedWordScope(myWord)).toBe('16기 대전 5반')
  })

  it('루트는 모든 단어를 지울 수 있다', () => {
    expect([globalWord, myWord, otherWord].every((item) => canDeleteBannedWord(item, root))).toBe(
      true,
    )
  })

  it('반장은 자기 반 단어만 지울 수 있다', () => {
    expect(canDeleteBannedWord(myWord, leader)).toBe(true)
    expect(canDeleteBannedWord(globalWord, leader)).toBe(false)
    expect(canDeleteBannedWord(otherWord, leader)).toBe(false)
  })
})
