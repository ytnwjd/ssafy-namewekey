/** 피드백 유형. 서버 Feedback.Category와 같은 순서 · 값이다. */
export const FEEDBACK_CATEGORIES = [
  { value: 'bug', label: '버그' },
  { value: 'inconvenience', label: '불편' },
  { value: 'idea', label: '제안' },
]

// 서버는 내용을 2000자까지 받는다. 뒤에 붙이는 환경 정보 몫을 남겨 둔다.
export const MAX_CONTENT_LENGTH = 1600
const MAX_ENVIRONMENT_LENGTH = 360
const MAX_PAGE_PATH_LENGTH = 200

export const SCREENSHOT_TYPES = ['image/png', 'image/jpeg', 'image/webp']
export const MAX_SCREENSHOT_BYTES = 5 * 1024 * 1024

/** 빈 입력값. 에러 화면에서 열면 유형을 버그로 시작한다. */
export function createFeedbackForm(category = 'bug') {
  return { category, content: '', screenshot: null }
}

/** 스크린샷 파일을 검사한다. 문제가 없으면 빈 문자열. */
export function validateScreenshot(file) {
  if (!file) {
    return ''
  }

  if (!SCREENSHOT_TYPES.includes(file.type)) {
    return 'PNG · JPG · WebP 이미지만 올릴 수 있어요.'
  }

  if (file.size > MAX_SCREENSHOT_BYTES) {
    return '스크린샷은 5MB 이하만 올릴 수 있어요.'
  }

  return ''
}

/** 필드별 에러 문구. 문제가 없는 필드는 빈 문자열. */
export function validateFeedbackForm(form) {
  const content = form.content.trim()

  return {
    category: FEEDBACK_CATEGORIES.some((item) => item.value === form.category)
      ? ''
      : '유형을 골라 주세요.',
    content: content ? '' : '내용을 입력해 주세요.',
    screenshot: validateScreenshot(form.screenshot),
  }
}

export const hasErrors = (errors) => Object.values(errors).some(Boolean)

/** 관리자가 재현할 때 필요한 브라우저 · 화면 정보. 개인 정보는 넣지 않는다. */
export function describeEnvironment({ navigator = {}, screen = {}, context = '' } = {}) {
  const lines = [
    context && `상황: ${context}`,
    navigator.userAgent && `브라우저: ${navigator.userAgent}`,
    screen.width && `화면: ${screen.width}×${screen.height}`,
  ].filter(Boolean)

  return lines.join('\n').slice(0, MAX_ENVIRONMENT_LENGTH)
}

/**
 * 서버로 보낼 FormData. 파일이 있어 FormData로 보내므로 키는 직접 snake_case로 쓴다.
 * 화면 경로의 쿼리 · 해시는 토큰 같은 값이 섞일 수 있어 뺀다.
 */
export function buildFeedbackData(form, { pagePath = '', environment = '' } = {}) {
  const content = form.content.trim()
  const data = new FormData()

  data.append('category', form.category)
  data.append('content', environment ? `${content}\n\n---\n${environment}` : content)
  data.append('page_path', pagePath.split(/[?#]/)[0].slice(0, MAX_PAGE_PATH_LENGTH))

  if (form.screenshot) {
    data.append('screenshot', form.screenshot)
  }

  return data
}

/** 보내기 실패를 필드 에러와 화면 아래 문구로 나눈다. */
export function feedbackSubmitError(error) {
  if (error?.code === 'TOO_MANY_REQUESTS') {
    const minutes = Math.max(1, Math.ceil((error.details?.retryAfter ?? 0) / 60))

    return {
      fields: {},
      message: `피드백은 1시간에 10번까지 보낼 수 있어요. ${minutes}분 후 다시 보내 주세요.`,
    }
  }

  if (error?.code === 'VALIDATION_ERROR') {
    const fields = {}

    for (const field of ['category', 'content', 'screenshot']) {
      const messages = error.details?.[field]

      if (messages?.length) {
        fields[field] = messages[0]
      }
    }

    return { fields, message: Object.keys(fields).length ? '' : error.message }
  }

  return {
    fields: {},
    message: error?.message || '피드백을 보내지 못했어요. 잠시 후 다시 시도해 주세요.',
  }
}
