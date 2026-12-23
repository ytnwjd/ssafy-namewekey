import {
  CAREER_OPTIONS,
  DEFAULT_JOB_FILTERS,
  jobTab,
  ORDERING_OPTIONS,
  SCRAP_ORDERING_OPTIONS,
} from '@/utils/jobs'

const textKeys = ['q', 'location', 'careerType', 'jobRole', 'skills']
const first = (value) => (typeof value === 'string' ? value : '')
const allowed = (value, options, fallback) =>
  options.some((option) => option.value === value) ? value : fallback

export function sameJobFilters(current, next) {
  return Object.keys(DEFAULT_JOB_FILTERS).every((key) => current[key] === next[key])
}

export function readJobsQuery(query = {}) {
  const filters = { ...DEFAULT_JOB_FILTERS }
  for (const key of textKeys) filters[key] = first(query[key])
  filters.careerType = allowed(filters.careerType, CAREER_OPTIONS, '')
  filters.isClosed = first(query.isClosed) === 'true'
  filters.ordering = allowed(first(query.ordering), ORDERING_OPTIONS, 'latest')
  const rawPage = first(query.page)
  const number = /^[1-9]\d*$/.test(rawPage) ? Number(rawPage) : 1
  return {
    tab: jobTab(first(query.tab)),
    page: Number.isSafeInteger(number) ? number : 1,
    filters,
    scrapOrdering: allowed(first(query.scrapOrdering), SCRAP_ORDERING_OPTIONS, '-created_at'),
  }
}

export function writeJobsQuery({ tab, page, filters, scrapOrdering }) {
  const query = {}
  if (tab !== 'all') query.tab = tab
  if (page > 1) query.page = String(page)
  for (const key of textKeys) {
    if (filters[key]) query[key] = filters[key]
  }
  if (filters.isClosed) query.isClosed = 'true'
  if (filters.ordering !== 'latest') query.ordering = filters.ordering
  if (scrapOrdering !== '-created_at') query.scrapOrdering = scrapOrdering
  return query
}
