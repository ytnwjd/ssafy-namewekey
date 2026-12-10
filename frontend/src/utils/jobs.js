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

export function careerLabel(value) {
  return CAREER_OPTIONS.find((option) => option.value === value)?.label || value || '미기재'
}

export function jobRoleLabel(value) {
  return JOB_ROLE_OPTIONS.find((option) => option.value === value)?.label || value
}

export function deadlineLabel(job) {
  if (job.isAlwaysOpen) {
    return '상시 채용'
  }

  if (!job.deadlineAt) {
    return '마감일 미정'
  }

  if (new Date(job.deadlineAt).getTime() < Date.now()) {
    return '채용 마감'
  }

  return `마감 ${formatDate(job.deadlineAt)}`
}

export function hasMatchScore(job) {
  return Number.isFinite(job.matchScore)
}
