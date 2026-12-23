import { describe, expect, it } from 'vitest'
import { missingJobSkillLabels } from '../src/utils/jobs'

describe('alternative skill labels', () => {
  it('shows the alternative expression for a missing group', () => {
    expect(
      missingJobSkillLabels({
        missingSkillSlugs: ['java', 'python'],
        alternativeSkillGroups: [{ skills: ['java', 'kotlin'], names: ['Java', 'Kotlin'] }],
      }),
    ).toEqual(['Java 또는 Kotlin', 'python'])
  })

  it('preserves legacy and satisfied group payloads', () => {
    expect(missingJobSkillLabels({ missingSkillSlugs: ['python'] })).toEqual(['python'])
    expect(missingJobSkillLabels({ missingSkillSlugs: [] })).toEqual([])
  })
})
