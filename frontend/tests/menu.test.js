import { describe, expect, it } from 'vitest'

import { isActiveMenu } from '@/utils/menu'

describe('현재 메뉴', () => {
  it.each([
    ['/', '/', true],
    ['/', '/wiki', false],
    ['/wiki', '/wiki', true],
    ['/wiki', '/wiki/3', true],
    ['/wiki', '/wikis', false],
    ['/wiki', '/', false],
    ['/wiki', '/companies/wiki', false],
  ])('메뉴 %s, 화면 %s → %s', (menu, current, expected) => {
    expect(isActiveMenu(menu, current)).toBe(expected)
  })
})
