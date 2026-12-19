import { beforeEach, describe, expect, it, vi } from 'vitest'

import client from '@/api/client'
import { sendFeedback } from '@/api/feedback'
import { useFeedbackDialog } from '@/composables/useFeedbackDialog'
import {
  buildFeedbackData,
  createFeedbackForm,
  describeEnvironment,
  FEEDBACK_CATEGORIES,
  feedbackSubmitError,
  hasErrors,
  MAX_SCREENSHOT_BYTES,
  validateFeedbackForm,
  validateScreenshot,
} from '@/utils/feedbackForm'

const image = (type = 'image/png', size = 10) => {
  const file = new File(['x'], 'screen.png', { type })

  Object.defineProperty(file, 'size', { value: size })

  return file
}

const form = (overrides = {}) => ({
  ...createFeedbackForm(),
  content: '버튼이 안 눌려요.',
  ...overrides,
})

describe('입력 검사', () => {
  it('유형은 서버와 같은 세 가지다', () => {
    expect(FEEDBACK_CATEGORIES.map((item) => item.value)).toEqual(['bug', 'inconvenience', 'idea'])
  })

  it('에러 화면에서 열면 버그로 시작한다', () => {
    expect(createFeedbackForm()).toEqual({ category: 'bug', content: '', screenshot: null })
    expect(createFeedbackForm('idea').category).toBe('idea')
  })

  it('올바른 입력은 에러가 없다', () => {
    const errors = validateFeedbackForm(form({ screenshot: image('image/webp') }))

    expect(hasErrors(errors)).toBe(false)
  })

  it('공백만 있는 내용과 모르는 유형을 막는다', () => {
    const errors = validateFeedbackForm(form({ category: 'spam', content: '   ' }))

    expect(errors).toEqual({
      category: '유형을 골라 주세요.',
      content: '내용을 입력해 주세요.',
      screenshot: '',
    })
  })

  it.each(['image/png', 'image/jpeg', 'image/webp'])('%s 스크린샷을 받는다', (type) => {
    expect(validateScreenshot(image(type))).toBe('')
  })

  it('다른 형식과 5MB를 넘는 파일을 막는다', () => {
    expect(validateScreenshot(image('image/gif'))).toBe('PNG · JPG · WebP 이미지만 올릴 수 있어요.')
    expect(validateScreenshot(image('image/png', MAX_SCREENSHOT_BYTES))).toBe('')
    expect(validateScreenshot(image('image/png', MAX_SCREENSHOT_BYTES + 1))).toBe(
      '스크린샷은 5MB 이하만 올릴 수 있어요.',
    )
  })

  it('스크린샷이 없어도 된다', () => {
    expect(validateScreenshot(null)).toBe('')
  })
})

describe('환경 정보', () => {
  it('상황 · 브라우저 · 화면 크기를 줄마다 적는다', () => {
    const text = describeEnvironment({
      navigator: { userAgent: 'TestBrowser/1.0' },
      screen: { width: 1440, height: 900 },
      context: '500 에러 화면',
    })

    expect(text).toBe('상황: 500 에러 화면\n브라우저: TestBrowser/1.0\n화면: 1440×900')
  })

  it('정보가 없으면 빈 문자열이고, 너무 길면 자른다', () => {
    expect(describeEnvironment()).toBe('')
    expect(describeEnvironment({ navigator: { userAgent: 'a'.repeat(1000) } })).toHaveLength(360)
  })
})

describe('보낼 데이터', () => {
  it('키를 snake_case로 쓰고 환경 정보를 내용 뒤에 붙인다', () => {
    const screenshot = image()

    const data = buildFeedbackData(form({ content: '  안 돼요  ', screenshot }), {
      pagePath: '/wiki/12',
      environment: '브라우저: TestBrowser/1.0',
    })

    expect(data.get('category')).toBe('bug')
    expect(data.get('content')).toBe('안 돼요\n\n---\n브라우저: TestBrowser/1.0')
    expect(data.get('page_path')).toBe('/wiki/12')
    expect(data.get('screenshot')).toBe(screenshot)
  })

  it('스크린샷과 환경 정보가 없으면 빼고, 경로의 쿼리 · 해시는 지운다', () => {
    const data = buildFeedbackData(form(), { pagePath: '/login?token=abc#top' })

    expect(data.get('content')).toBe('버튼이 안 눌려요.')
    expect(data.get('page_path')).toBe('/login')
    expect(data.has('screenshot')).toBe(false)
  })

  it('경로는 200자까지 보낸다', () => {
    const data = buildFeedbackData(form(), { pagePath: `/${'a'.repeat(300)}` })

    expect(data.get('page_path')).toHaveLength(200)
  })

  it('FormData 그대로 /feedback/에 보낸다', async () => {
    const post = vi.spyOn(client, 'post').mockResolvedValue({ id: 1 })
    const data = buildFeedbackData(form())

    await sendFeedback(data)

    expect(post).toHaveBeenCalledExactlyOnceWith('/feedback/', data)
    post.mockRestore()
  })
})

describe('보내기 실패', () => {
  it('횟수 제한이면 남은 시간을 분으로 알려 준다', () => {
    const result = feedbackSubmitError({ code: 'TOO_MANY_REQUESTS', details: { retryAfter: 125 } })

    expect(result).toEqual({
      fields: {},
      message: '피드백은 1시간에 10번까지 보낼 수 있어요. 3분 후 다시 보내 주세요.',
    })
  })

  it('필드 에러는 필드 아래에 보여 준다', () => {
    const result = feedbackSubmitError({
      code: 'VALIDATION_ERROR',
      message: '입력값을 확인해 주세요.',
      details: { screenshot: ['PNG · JPG · WebP 이미지만 올릴 수 있어요.'] },
    })

    expect(result).toEqual({
      fields: { screenshot: 'PNG · JPG · WebP 이미지만 올릴 수 있어요.' },
      message: '',
    })
  })

  it('화면에 없는 필드 에러는 서버 문구를 그대로 보여 준다', () => {
    const result = feedbackSubmitError({
      code: 'VALIDATION_ERROR',
      message: '입력값을 확인해 주세요.',
      details: { pagePath: ['화면 경로는 /로 시작해야 해요.'] },
    })

    expect(result).toEqual({ fields: {}, message: '입력값을 확인해 주세요.' })
  })

  it('그 밖의 에러는 서버 문구, 없으면 기본 문구를 쓴다', () => {
    expect(feedbackSubmitError({ code: 'NETWORK_ERROR', message: '연결 안 됨' }).message).toBe(
      '연결 안 됨',
    )
    expect(feedbackSubmitError(new Error('')).message).toBe(
      '피드백을 보내지 못했어요. 잠시 후 다시 시도해 주세요.',
    )
  })
})

describe('피드백 창 열기', () => {
  let dialog

  beforeEach(() => {
    dialog = useFeedbackDialog()
    dialog.close()
  })

  it('어디서 열어도 같은 상태를 본다', () => {
    useFeedbackDialog().open({ category: 'bug', context: '500 에러 화면' })

    expect(dialog.request.value).toEqual({ category: 'bug', context: '500 에러 화면' })
  })

  it('기본은 버그 유형이고 닫으면 null이다', () => {
    dialog.open()

    expect(dialog.request.value).toEqual({ category: 'bug', context: '' })

    dialog.close()

    expect(dialog.request.value).toBeNull()
  })
})
