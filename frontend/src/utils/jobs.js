import { formatDate } from '@/utils/date'

export const CAREER_OPTIONS = [
  { label: '전체 경력', value: '' },
  { label: '신입', value: 'new' },
  { label: '경력', value: 'experienced' },
  { label: '경력 무관', value: 'any' },
]

export const JOB_ROLE_OPTIONS = [
  { label: '전체 직군', value: '' },
  { label: '백엔드', value: 'backend' },
  { label: '프론트엔드', value: 'frontend' },
  { label: '모바일', value: 'mobile' },
  { label: '데이터', value: 'data' },
  { label: 'AI', value: 'ai' },
  { label: 'DevOps', value: 'devops' },
]

export const ORDERING_OPTIONS = [
  { label: '최신순', value: 'latest' },
  { label: '마감일순', value: 'deadline' },
  { label: '매칭 점수순', value: 'match' },
]

export const DEFAULT_JOB_FILTERS = Object.freeze({
  q: '',
  location: '',
  careerType: '',
  jobRole: '',
  skills: '',
  isClosed: false,
  ordering: 'latest',
})

export const CLOSED_OPTIONS = [
  { label: '채용 중', value: false },
  { label: '채용 마감', value: true },
]

export const SCRAP_ORDERING_OPTIONS = [
  { label: '최근 스크랩순', value: '-created_at' },
  { label: '마감일순', value: 'deadline_at' },
]

export function careerLabel(value) {
  return CAREER_OPTIONS.find((option) => option.value === value)?.label || value || '미기재'
}

export function jobRoleLabel(value) {
  return JOB_ROLE_OPTIONS.find((option) => option.value === value)?.label || value
}

export function deadlineLabel(job) {
  if (job.isClosed === true) {
    return '채용 마감'
  }

  if (job.isAlwaysOpen) {
    return '상시 채용'
  }

  if (!job.deadlineAt) {
    return '마감일 미정'
  }

  if (typeof job.isClosed !== 'boolean' && new Date(job.deadlineAt).getTime() < Date.now()) {
    return '채용 마감'
  }

  return `마감 ${formatDate(job.deadlineAt)}`
}

export function hasMatchScore(job) {
  return Number.isFinite(job.matchScore)
}

export function jobTab(tab) {
  return tab === 'recommended' || tab === 'scraps' ? tab : 'all'
}
