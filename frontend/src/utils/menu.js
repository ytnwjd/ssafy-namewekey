/** 주 메뉴. */
export const MENU_ITEMS = [
  { path: '/', label: '홈' },
  { path: '/wiki', label: '위키' },
  { path: '/trends', label: '트렌드' },
  { path: '/jobs', label: '채용' },
  { path: '/posts', label: '자료 공유' },
  { path: '/chat', label: '채팅' },
  { path: '/companies', label: '기업 위키' },
]

/** 지금 화면이 이 메뉴에 속하는지. 하위 화면(/wiki/3)도 포함하고, 홈은 정확히 같을 때만 속한다. */
export function isActiveMenu(menuPath, currentPath) {
  if (menuPath === '/') {
    return currentPath === '/'
  }

  return currentPath === menuPath || currentPath.startsWith(`${menuPath}/`)
}
