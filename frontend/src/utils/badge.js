/**
 * 배지 종류. 디자인 시스템의 컴포넌트 적용 예와 맞춘다.
 * neutral 기본 · green 새 항목 · owned 보유 · missing 미보유 · hot HOT · LIVE · deadline 마감 임박
 */
export const BADGE_VARIANTS = ['neutral', 'green', 'owned', 'missing', 'hot', 'deadline']

/** 태그에 보여 줄 글자. 해시태그면 앞에 #을 한 번만 붙인다. */
export function tagText(label, hash = false) {
  const text = String(label ?? '').trim()

  if (!hash) {
    return text
  }

  return `#${text.replace(/^#+/, '')}`
}
