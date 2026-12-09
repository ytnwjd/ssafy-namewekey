/** 금칙어 최대 길이. 서버 banned_word.word와 같다. */
export const BANNED_WORD_MAX_LENGTH = 50

/** 서버와 같은 규칙으로 정리한 금칙어. 앞뒤 공백을 빼고 공백을 하나로 줄이고 소문자로. */
export function normalizeBannedWord(word) {
  return String(word ?? '')
    .trim()
    .split(/\s+/)
    .join(' ')
    .toLowerCase()
}

/** 적용 범위 이름. 반이 없으면 모든 반에 적용된다. */
export function bannedWordScope(item) {
  return item.class?.name ?? '모든 반'
}

/** 지울 수 있는지. 루트는 모두, 반장은 자기 반 단어만 (모든 반 단어는 보기만). */
export function canDeleteBannedWord(item, user) {
  if (user?.role === 'root') {
    return true
  }

  return Boolean(item.class) && item.class.id === user?.class?.id
}
