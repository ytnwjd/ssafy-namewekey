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

export function normalizeJobInfo(value) {
  if (value === null || value === undefined) return ''

  const normalized = String(value).trim()

  if (['', 'null', 'undefined', 'none', 'nan'].includes(normalized.toLowerCase())) {
    return ''
  }

  return normalized
}

export function joinJobInfo(values) {
  return values.map(normalizeJobInfo).filter(Boolean).join(' · ')
}

export function careerLabel(value, fallback = '미기재') {
  const normalized = normalizeJobInfo(value)

  if (!normalized) return fallback

  return CAREER_OPTIONS.find((option) => option.value === normalized)?.label || normalized
}

export function jobRoleLabel(value) {
  return JOB_ROLE_OPTIONS.find((option) => option.value === value)?.label || value
}

export function deadlineLabel(job, fallback = '마감일 미정') {
  if (job.isClosed === true) {
    return '채용 마감'
  }

  if (job.isAlwaysOpen) {
    return '상시 채용'
  }

  const deadline = normalizeJobInfo(job.deadlineAt)
  const formatted = deadline ? formatDate(deadline) : ''

  if (!formatted) {
    return fallback
  }

  if (typeof job.isClosed !== 'boolean' && new Date(deadline).getTime() < Date.now()) {
    return '채용 마감'
  }

  return `마감 ${formatted}`
}

export function hasMatchScore(job) {
  return Number.isFinite(job.matchScore)
}

export function jobTab(tab) {
  return tab === 'recommended' || tab === 'scraps' ? tab : 'all'
}

// A missing group is represented by one slug in the legacy score payload.
export function missingJobSkillLabels(job) {
  const missing = job.missingSkillSlugs || []
  const groups = job.alternativeSkillGroups || []
  return missing.map((slug) => {
    const group = groups.find((item) => item.skills.includes(slug))
    return group ? group.names.join(' 또는 ') : slug
  })
}
