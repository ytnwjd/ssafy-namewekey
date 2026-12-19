/** 처리 상태. 서버 Feedback.Status와 같은 값이다. */
export const FEEDBACK_STATUSES = [
  { value: 'new', label: '새로 옴' },
  { value: 'checked', label: '확인함' },
  { value: 'done', label: '반영함' },
]

/** 목록 위 탭. 매일 새 피드백부터 확인하므로 '새로 옴'이 먼저다. */
export const STATUS_TABS = [...FEEDBACK_STATUSES, { value: null, label: '전체' }]

const CATEGORY_LABELS = { bug: '버그', inconvenience: '불편', idea: '제안' }

export const MAX_MEMO_LENGTH = 500

/** 유형 이름. 모르는 값은 그대로 보여 준다. */
export const categoryLabel = (value) => CATEGORY_LABELS[value] ?? value

/** 상태 이름. 모르는 값은 그대로 보여 준다. */
export const statusLabel = (value) =>
  FEEDBACK_STATUSES.find((item) => item.value === value)?.label ?? value

/** 유형 배지 색. 버그만 눈에 띄게 한다. */
export const categoryBadge = (value) => (value === 'bug' ? 'missing' : 'neutral')

/** 상태 배지 색. 아직 안 본 피드백만 초록으로. */
export const statusBadge = (value) => (value === 'new' ? 'green' : 'neutral')

// 피드백 창이 내용 뒤에 붙이는 환경 정보의 구분선
const ENVIRONMENT_SEPARATOR = '\n\n---\n'

/** 사용자가 쓴 내용과 자동으로 붙은 브라우저 · 화면 정보를 나눈다. */
export function splitContent(content) {
  const index = content.lastIndexOf(ENVIRONMENT_SEPARATOR)

  if (index < 0) {
    return { body: content, environment: '' }
  }

  return {
    body: content.slice(0, index),
    environment: content.slice(index + ENVIRONMENT_SEPARATOR.length),
  }
}

/** 처리 창에서 바뀐 값만 골라 보낸다. 바뀐 것이 없으면 null. */
export function changedFields(feedback, { status, adminMemo }) {
  const memo = adminMemo.trim()
  const changes = {}

  if (status !== feedback.status) {
    changes.status = status
  }

  if (memo !== feedback.adminMemo) {
    changes.adminMemo = memo
  }

  return Object.keys(changes).length ? changes : null
}
