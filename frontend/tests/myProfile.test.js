import { describe, expect, it } from 'vitest'

import {
  mergeSavedProfile,
  skillAddedMessage,
  toProfileChanges,
  toProfileFailure,
  toProfileForm,
  validateProfileForm,
  validateProfileImage,
} from '@/utils/myProfile'

const profile = {
  headline: '백엔드를 꿈꿔요',
  githubUrl: 'https://github.com/ssafy',
  desiredRoles: [
    { slug: 'frontend', name: '프론트엔드' },
    { slug: 'backend', name: '백엔드' },
  ],
  isDemoConsented: false,
}

describe('toProfileForm', () => {
  it('희망 직군을 순서대로 slug 배열로 바꾼다', () => {
    expect(toProfileForm(profile)).toEqual({
      headline: '백엔드를 꿈꿔요',
      githubUrl: 'https://github.com/ssafy',
      desiredRoles: ['frontend', 'backend'],
      isDemoConsented: false,
    })
  })

  it('빈 값은 빈 문자열 · 빈 배열로 둔다', () => {
    expect(toProfileForm({})).toEqual({
      headline: '',
      githubUrl: '',
      desiredRoles: [],
      isDemoConsented: false,
    })
  })
})

describe('validateProfileForm', () => {
  const valid = toProfileForm(profile)

  it('올바르면 오류가 없다', () => {
    expect(validateProfileForm(valid, valid)).toEqual({})
    expect(validateProfileForm({ ...valid, githubUrl: '' }, valid)).toEqual({})
    expect(validateProfileForm({ ...valid, githubUrl: 'http://www.github.com/a/' }, valid)).toEqual(
      {},
    )
  })

  it.each(['https://gitlab.com/a', 'https://github.com/', 'github.com/a', '깃허브'])(
    'GitHub 주소가 아니면 막는다: %s',
    (githubUrl) => {
      expect(validateProfileForm({ ...valid, githubUrl }, valid).githubUrl).toBeTruthy()
    },
  )

  it('한 줄 소개는 100자까지', () => {
    expect(validateProfileForm({ ...valid, headline: '가'.repeat(100) }, valid)).toEqual({})
    expect(
      validateProfileForm({ ...valid, headline: '가'.repeat(101) }, valid).headline,
    ).toBeTruthy()
  })

  it('원래 직군이 없던 계정은 직군 없이도 저장할 수 있다', () => {
    const empty = { ...valid, desiredRoles: [] }

    expect(validateProfileForm(empty, empty)).toEqual({})
  })

  it('희망 직군은 1~3개', () => {
    expect(validateProfileForm({ ...valid, desiredRoles: [] }, valid).desiredRoles).toBeTruthy()
    expect(
      validateProfileForm({ ...valid, desiredRoles: ['a', 'b', 'c', 'd'] }, valid).desiredRoles,
    ).toBeTruthy()
  })
})

describe('toProfileChanges', () => {
  const original = toProfileForm(profile)

  it('바뀐 게 없으면 빈 객체', () => {
    expect(toProfileChanges({ ...original, headline: ' 백엔드를 꿈꿔요 ' }, original)).toEqual({})
  })

  it('바뀐 필드만 담고 앞뒤 공백을 뗀다', () => {
    const form = { ...original, headline: ' 데이터 엔지니어 ', isDemoConsented: true }

    expect(toProfileChanges(form, original)).toEqual({
      headline: '데이터 엔지니어',
      isDemoConsented: true,
    })
  })

  it('희망 직군은 순서가 바뀌어도 바뀐 것으로 본다', () => {
    const form = { ...original, desiredRoles: ['backend', 'frontend'] }

    expect(toProfileChanges(form, original)).toEqual({ desiredRoles: ['backend', 'frontend'] })
  })
})

describe('toProfileFailure', () => {
  it('칸별 문구가 있으면 칸에 붙인다', () => {
    const error = { message: '입력값을 확인해 주세요.', details: { githubUrl: ['형식 오류'] } }

    expect(toProfileFailure(error)).toEqual({ fields: { githubUrl: '형식 오류' }, message: '' })
  })

  it('칸이 없으면 전체 문구를 쓴다', () => {
    expect(toProfileFailure({ message: '서버 오류' })).toEqual({ fields: {}, message: '서버 오류' })
  })
})

describe('validateProfileImage', () => {
  it('PNG · JPG · WebP 5MB 이하만 통과', () => {
    expect(validateProfileImage({ type: 'image/png', size: 1000 })).toBe('')
    expect(validateProfileImage({ type: 'image/webp', size: 5 * 1024 * 1024 })).toBe('')
  })

  it('다른 형식이나 큰 파일은 막는다', () => {
    expect(validateProfileImage({ type: 'image/gif', size: 1000 })).toBeTruthy()
    expect(validateProfileImage({ type: 'image/jpeg', size: 5 * 1024 * 1024 + 1 })).toBeTruthy()
  })
})

describe('mergeSavedProfile', () => {
  const current = {
    headline: '이전',
    skills: [{ slug: 'java', name: 'Java', level: 2 }],
    profileImage: '/media/new.png',
  }
  const saved = { headline: '새 소개', skills: [], profileImage: '/media/old.png' }

  it('기본 정보는 저장 응답으로, 보유 기술 · 사진은 지금 화면 값으로', () => {
    expect(mergeSavedProfile(current, saved)).toEqual({
      headline: '새 소개',
      skills: current.skills,
      profileImage: '/media/new.png',
    })
  })

  it('사진을 지운 뒤 늦게 온 응답도 빈 사진을 유지한다', () => {
    expect(mergeSavedProfile({ ...current, profileImage: '' }, saved).profileImage).toBe('')
  })

  it('처음 불러올 때는 응답 그대로', () => {
    expect(mergeSavedProfile(null, saved)).toBe(saved)
  })
})

describe('skillAddedMessage', () => {
  it('위키 섹션을 만들었을 때만 위키를 말한다', () => {
    expect(skillAddedMessage('Java', true)).toContain('취준 현황')
    expect(skillAddedMessage('Java', false)).toBe('Java을(를) 추가했어요.')
  })
})
