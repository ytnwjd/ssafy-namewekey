// 공지 관리 화면에서 같이 쓰는 값 · 함수

/** 서버 notice.title · 요청 본문 길이와 같다. */
export const NOTICE_TITLE_MAX = 150
export const NOTICE_BODY_MAX = 5000

/** 목록 탭. value는 is_active 조건 (null이면 전체) */
export const NOTICE_TABS = [
  { value: true, label: '게시 중' },
  { value: false, label: '내린 공지' },
  { value: null, label: '전체' },
]

/** 공지 범위 이름. 반이 없으면 모든 반 공지 */
export function noticeScope(notice) {
  return notice.class?.name ?? '모든 반'
}

/** 고칠 수 있는지. 루트는 모두, 반장은 자기 반 공지만 (모든 반 공지는 보기만) */
export function canEditNotice(notice, user) {
  if (user?.role === 'root') {
    return true
  }

  return Boolean(notice.class) && notice.class.id === user?.class?.id
}

/** 편집 창 초기값. notice가 없으면 새 공지 */
export function createNoticeDraft(notice = null) {
  return {
    title: notice?.title ?? '',
    body: notice?.body ?? '',
    isPinned: notice?.isPinned ?? false,
    classId: notice?.class?.id ?? null,
  }
}

/** 저장 전에 화면에서 먼저 막을 문제. 없으면 빈 문자열 */
export function noticeTitleError(title) {
  if (!title.trim()) {
    return '제목을 입력해 주세요.'
  }

  return title.trim().length > NOTICE_TITLE_MAX
    ? `제목은 ${NOTICE_TITLE_MAX}자까지 쓸 수 있어요.`
    : ''
}

/** 수정 요청에 보낼 바뀐 값만. 바뀐 게 없으면 null (범위는 바꿀 수 없어 빼고 본다) */
export function changedNoticeFields(notice, draft) {
  const changes = {}
  const title = draft.title.trim()

  if (title !== notice.title) changes.title = title
  if (draft.body !== notice.body) changes.body = draft.body
  if (draft.isPinned !== notice.isPinned) changes.isPinned = draft.isPinned

  return Object.keys(changes).length ? changes : null
}
