/**
 * 관리자 화면에 보여 줄 역할 이름. 관리자가 아니면 빈 문자열.
 * 반장은 맡은 반 이름을 붙이고, 반 정보가 없으면 "반장"만 쓴다.
 */
export function adminRoleLabel(user) {
  if (user?.role === 'root') {
    return '루트 관리자'
  }

  if (user?.role === 'leader') {
    return user.class?.name ? `${user.class.name} 반장` : '반장'
  }

  return ''
}

/** 역할 배지 색. 루트는 피치, 반장은 초록 */
export function adminRoleBadge(user) {
  return user?.role === 'root' ? 'missing' : 'green'
}
