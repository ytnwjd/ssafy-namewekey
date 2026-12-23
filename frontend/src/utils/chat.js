/** 채팅 화면 계산. 메시지는 오래된 것부터 아래로 쌓는다. */

import { formatDate } from '@/utils/date'

export const MESSAGE_MAX = 1000

// 서버가 연결을 닫은 이유 (consumers.py)
export const CLOSE_UNAUTHORIZED = 4401
export const CLOSE_FORBIDDEN = 4403

// 같은 사람이 이 시간 안에 이어 보내면 이름을 다시 쓰지 않는다
const GROUP_GAP_MS = 5 * 60 * 1000

/** next 주소에서 cursor 값만 꺼낸다. 없으면 null. */
export function cursorOf(next) {
  if (!next) {
    return null
  }

  return new URL(next, 'http://localhost').searchParams.get('cursor')
}

/** 메시지를 id순으로 합친다. 같은 메시지가 두 번 와도 한 번만 남긴다. */
export function mergeMessages(current, incoming) {
  const byId = new Map(current.map((message) => [message.id, message]))

  for (const message of incoming) {
    byId.set(message.id, message)
  }

  return [...byId.values()].sort((a, b) => a.id - b.id)
}

/** 화면에 보일 본문. 숨긴 · 삭제된 메시지는 안내 문구. */
export function messageText(message) {
  if (message.isHidden) {
    return '관리자가 숨긴 메시지예요.'
  }

  if (message.isDeleted) {
    return '삭제된 메시지예요.'
  }

  return message.content ?? ''
}

/** 사진이 없을 때 쓸 이름 글자. 성이 같은 사람이 많아 둘째 글자를 쓴다. 탈퇴했으면 "?". */
export function senderInitial(message) {
  const name = message.sender?.name ?? ''

  return name[1] ?? name[0] ?? '?'
}

/** 보낸 사람 이름. 탈퇴했으면 "탈퇴한 사용자". */
export function senderName(message) {
  return message.sender?.name ?? '탈퇴한 사용자'
}

/** 맨 위 메시지거나 앞 메시지와 날짜(KST)가 다르면 그 위에 날짜를 보여 준다. */
export function startsDay(previous, message) {
  return !previous || formatDate(previous.createdAt) !== formatDate(message.createdAt)
}

/** 날짜가 바뀌었거나, 앞 메시지와 다른 사람이거나, 5분 넘게 지났으면 이름을 보여 준다. */
export function startsGroup(previous, message) {
  if (startsDay(previous, message) || message.messageType === 'system') {
    return true
  }

  if ((previous.sender?.id ?? null) !== (message.sender?.id ?? null)) {
    return true
  }

  return new Date(message.createdAt) - new Date(previous.createdAt) > GROUP_GAP_MS
}

/** 보낼 본문. 앞뒤 공백을 빼고, 비었거나 너무 길면 안내 문구를 돌려준다. */
export function draftError(text) {
  const content = text.trim()

  if (!content) {
    return '메시지를 입력해 주세요.'
  }

  if (content.length > MESSAGE_MAX) {
    return `메시지는 ${MESSAGE_MAX}자까지 보낼 수 있어요.`
  }

  return ''
}

/** 새 메시지가 온 방을 맨 위로 올리고 마지막 메시지를 바꾼다. */
export function bumpRoom(rooms, message) {
  const room = rooms.find((item) => item.id === message.roomId)

  if (!room) {
    return rooms
  }

  const updated = {
    ...room,
    lastMessageAt: message.createdAt,
    lastMessage: {
      id: message.id,
      content: message.content,
      senderName: message.sender?.name ?? null,
      createdAt: message.createdAt,
    },
  }

  return [updated, ...rooms.filter((item) => item.id !== room.id)]
}

/** 방 아이콘 글자. 반 전체방은 "반", 나머지는 이름 첫 글자. */
export function roomInitial(room) {
  return room.roomType === 'all' ? '반' : ([...room.name.trim()][0] ?? '')
}

/** 목록에 보일 마지막 메시지 한 줄. */
export function lastMessagePreview(room) {
  const message = room.lastMessage

  if (!message) {
    return '아직 메시지가 없어요.'
  }

  const text = message.content ?? '볼 수 없는 메시지예요.'

  return message.senderName ? `${message.senderName}: ${text}` : text
}

// 안 읽은 수는 이보다 크면 "99+"로 줄여 보여 준다
const UNREAD_MAX = 99

/** 목록 배지 글자. 0이면 빈 문자열. */
export function unreadLabel(count) {
  if (!count) {
    return ''
  }

  return count > UNREAD_MAX ? `${UNREAD_MAX}+` : String(count)
}

/** 한 방의 안 읽은 수를 바꾼 새 목록. */
export function setUnread(rooms, roomId, count) {
  return rooms.map((room) => (room.id === roomId ? { ...room, unreadCount: count } : room))
}

/** 서버에서 새로 받은 목록의 안 읽은 수만 옮긴 목록. 나머지(정렬 · 마지막 메시지)는 그대로 둔다. */
export function mergeUnread(rooms, fresh) {
  const counts = new Map(fresh.map((room) => [room.id, room.unreadCount]))

  return rooms.map((room) =>
    counts.has(room.id) ? { ...room, unreadCount: counts.get(room.id) } : room,
  )
}
