/** 반마다 둘 수 있는 반장 수. 서버 CLASS_LEADER_LIMIT과 같다. */
export const CLASS_LEADER_LIMIT = 2

/** 반장 수. */
export function countLeaders(members) {
  return members.filter((member) => member.role === 'leader').length
}

/** 이 구성원을 반장으로 지정할 수 있는지. 반장이 이미 다 찼으면 안 된다. */
export function canAssignLeader(member, members) {
  return member.role !== 'leader' && countLeaders(members) < CLASS_LEADER_LIMIT
}

/** 반장 현황 문구. 예: "반장 1 / 2명". */
export function leaderSummary(members) {
  return `반장 ${countLeaders(members)} / ${CLASS_LEADER_LIMIT}명`
}
